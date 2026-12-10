"""Row-level security: the database hides what a role may not see, even if an app check were missing.

These tests skip the API and query the database directly as the app's own role, saying who they act for the way
the app does after sign-in. Then they check what that person can and cannot touch.
"""
import pytest
from sqlalchemy.exc import DBAPIError

from app.config import MIGRATION_DATABASE_URL
from app.db import get_db
from tests.helpers import user_id

DECOYS = {"KV-2026-BLR-0003", "KV-2026-BLR-0006", "KV-2026-MYS-0002", "KV-2026-MYS-0005", "KV-2026-DEL-0004"}


def _as(role: str, username: str | None = None, station: str | None = None, url: str | None = None):
    db_cm = get_db(url=url)
    db = db_cm.__enter__()
    db.set_actor(role, user_id(username) if username else None, station)
    return db_cm, db


def visible(role: str, username: str | None = None, station: str | None = None, table: str = "cases", url: str | None = None) -> set:
    cm, db = _as(role, username, station, url)
    try:
        col = "id" if table == "cases" else "case_id"
        return {r[col] for r in db.execute(f"SELECT DISTINCT {col} FROM {table}")}
    finally:
        cm.__exit__(None, None, None)


def test_officer_sees_only_cases_assigned_to_them(story):
    a, b = story.ids["a"], story.ids["b"]
    assert visible("officer", "kavitha.rao", "BLR-S") == {a}
    assert visible("officer", "meena.iyer", "BLR-S") == {b}
    assert visible("officer", "rohit.sharma", "BLR-S") == set()
    assert visible("officer", "meena.iyer", "BLR-S", table="vault_fields") == {b}


def test_supervisor_sees_own_station_only_and_never_decoys(story):
    a, b, c = story.ids["a"], story.ids["b"], story.ids["c"]
    assert visible("supervisor", "prakash.reddy", "BLR-S") == {a, b}
    assert visible("supervisor", "vikram.singh", "DEL-C") == {c}
    assert visible("supervisor", "vikram.singh", "DEL-C", table="public_copies") == {c}
    assert visible("supervisor", "shalini.hegde", "MYS-C") == set()


def test_honey_account_sees_nothing(story):
    assert visible("supervisor", "sysadmin", None) == set()


def test_survivor_sees_only_their_own_complaints(story):
    assert visible("survivor", None, None) == set()  # no user id: nothing
    cm, db = _as("survivor")
    try:
        owner = db.execute("SELECT id FROM users WHERE role = 'survivor' ORDER BY id LIMIT 1").fetchone()["id"]
        db.set_actor("survivor", owner)
        assert {r["id"] for r in db.execute("SELECT id FROM cases")} == {story.ids["a"], story.ids["b"], story.ids["c"]}
        db.set_actor("survivor", owner + 999)
        assert db.execute("SELECT COUNT(*) FROM cases").fetchone()[0] == 0
    finally:
        cm.__exit__(None, None, None)


def test_security_admin_sees_decoy_rows_but_no_case_data(story):
    assert visible("security", "anita.desai") == DECOYS
    for table in ("vault_fields", "vault_files", "reveals", "calls", "public_copies"):
        assert visible("security", "anita.desai", table=table) == set(), table


def test_a_request_that_has_not_signed_in_sees_nothing(story):
    for table in ("cases", "vault_fields", "reveals", "public_copies"):
        assert visible("auth", table=table) == set(), table


def test_policies_bind_the_table_owner_too(story):
    """FORCE row-level security: a deployment with a single database role is protected the same way."""
    assert visible("auth", url=MIGRATION_DATABASE_URL) == set()
    assert visible("officer", "meena.iyer", "BLR-S", url=MIGRATION_DATABASE_URL) == {story.ids["b"]}


def test_officer_cannot_change_or_add_to_a_case_that_is_not_theirs(story):
    a = story.ids["a"]
    cm, db = _as("officer", "meena.iyer", "BLR-S")
    try:
        assert db.execute("UPDATE cases SET status = 'investigating' WHERE id = ?", (a,)).rowcount == 0
        assert db.execute("DELETE FROM vault_fields WHERE case_id = ?", (a,)).rowcount == 0
        with pytest.raises(DBAPIError, match="row-level security"):
            db.execute("INSERT INTO calls(case_id, officer_id, relay_number, created_at) VALUES (?,?,?,?)",
                       (a, user_id("meena.iyer"), "+91 80 0000 0000", "2026-01-01T00:00:00+00:00"))
    finally:
        db.rollback()
        cm.__exit__(None, None, None)


def test_officer_cannot_move_a_case_to_themselves(story):
    a = story.ids["a"]
    cm, db = _as("officer", "kavitha.rao", "BLR-S")
    try:
        with pytest.raises(DBAPIError, match="row-level security"):
            db.execute("UPDATE cases SET assigned_officer_id = ? WHERE id = ?", (user_id("meena.iyer"), a))
    finally:
        db.rollback()
        cm.__exit__(None, None, None)


def test_the_app_role_cannot_rewrite_history_or_the_schema(story):
    cm, db = _as("system")
    try:
        for statement in ("UPDATE audit_log SET detail = 'x' WHERE id = 1", "DELETE FROM audit_log WHERE id = 1",
                          "ALTER TABLE cases ADD COLUMN x TEXT", "DROP TABLE alerts"):
            with pytest.raises(DBAPIError, match="permission denied|must be owner"):
                db.execute(statement)
            db.rollback()
    finally:
        cm.__exit__(None, None, None)


def test_case_probe_says_only_decoy_other_or_nothing(story):
    cm, db = _as("officer", "meena.iyer", "BLR-S")
    try:
        assert db.case_probe("KV-2026-BLR-0003") == "decoy"
        assert db.case_probe(story.ids["a"]) == "other"
        assert db.case_probe("KV-2026-BLR-9999") is None
        assert db.execute("SELECT COUNT(*) FROM cases").fetchone()[0] == 1  # still acting as Meena afterwards
    finally:
        cm.__exit__(None, None, None)


def test_server_refuses_a_database_role_that_skips_these_rules(kv, monkeypatch):
    """A superuser (or BYPASSRLS) role ignores every policy, so outside demo mode the server will not start with one."""
    import os

    from app import config, db as dbmod
    superuser = os.environ.get("KAVACH_TEST_SUPERUSER_URL", "postgresql+psycopg://postgres:postgres_dev@localhost:5433/kavach_test")
    dbmod.check_role()  # the app's own role is fine
    monkeypatch.setattr(config, "DEMO_MODE", False)
    with pytest.raises(RuntimeError, match="bypasses row-level security"):
        dbmod.check_role(superuser)
