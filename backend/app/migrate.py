"""Run the Alembic migrations as the table owner, then give the app's own database role what it needs.

    python -m app.migrate            (from backend/; also runs on every start-up)

Several servers starting at once queue on an advisory lock, so a migration never runs twice in parallel.
"""
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from .config import DATABASE_URL, MIGRATION_DATABASE_URL

BACKEND = Path(__file__).resolve().parent.parent
MIGRATION_LOCK = 0x4B415643  # "KAVC"


def app_role(url: str = DATABASE_URL, owner_url: str = MIGRATION_DATABASE_URL) -> str | None:
    """The login role the API uses, if it differs from the owner (a single-role deployment has no separate grants)."""
    app, owner = make_url(url).username, make_url(owner_url).username
    return app if app and app != owner else None


def grant_app_role(conn, role: str) -> None:
    """The app may read and write rows (subject to row-level security) but never change the schema, and it may only
    add to the audit log, never edit or delete it."""
    q = conn.exec_driver_sql("SELECT quote_ident(%s)", (role,)).scalar()
    conn.exec_driver_sql(f"GRANT USAGE ON SCHEMA public TO {q}")
    conn.exec_driver_sql(f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {q}")
    conn.exec_driver_sql(f"REVOKE UPDATE, DELETE, TRUNCATE ON audit_log FROM {q}")
    conn.exec_driver_sql(f"REVOKE ALL ON alembic_version FROM {q}")
    conn.exec_driver_sql(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {q}")
    conn.exec_driver_sql(f"GRANT EXECUTE ON FUNCTION kavach_case_probe(text) TO {q}")


def upgrade(owner_url: str = MIGRATION_DATABASE_URL, url: str = DATABASE_URL) -> None:
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "alembic"))
    engine = create_engine(owner_url)
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT pg_advisory_lock(:k)"), {"k": MIGRATION_LOCK})
            try:
                cfg.attributes["connection"] = conn
                command.upgrade(cfg, "head")
                conn.commit()
                role = app_role(url, owner_url)
                if role:
                    grant_app_role(conn, role)
                    conn.commit()
            finally:
                conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": MIGRATION_LOCK})
                conn.commit()
    finally:
        engine.dispose()


if __name__ == "__main__":
    upgrade()
    print("Database is up to date.")
