"""PostgreSQL storage through SQLAlchemy 2. Identity data never sits in these tables in plain text: it lives in vault_*
as AES-GCM ciphertext. The schema is owned by Alembic (backend/alembic); see models.py for the table definitions.

The app talks to the database through `DB`, a thin wrapper that keeps the query style the code has always used
(`db.execute("... WHERE id = ?", (x,)).fetchone()`, rows readable by column name or position) on top of a SQLAlchemy
connection. Each request gets one connection and one transaction, committed before the response is sent.

Every transaction also tells Postgres who is asking (`set_actor`), and row-level security policies use that to decide
which rows exist for this request (see the 0002 migration). The app's own access checks still run first.
"""
import re
from contextlib import contextmanager
from datetime import datetime, timezone
from functools import lru_cache

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, Engine

from .config import DATABASE_URL


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@lru_cache(maxsize=4)
def engine(url: str | None = None) -> Engine:
    url = url or DATABASE_URL
    if not url:
        raise RuntimeError("DATABASE_URL is not set. See docs/configuration.md.")
    return create_engine(url, pool_pre_ping=True, pool_size=5, max_overflow=10, future=True)


_QMARK = re.compile(r"\?")


@lru_cache(maxsize=2048)
def _named(sql: str) -> tuple[str, int]:
    """'a = ? AND b = ?' -> 'a = :p0 AND b = :p1' (no query in Kavach puts a literal ? inside a string)."""
    count = 0

    def sub(_m):
        nonlocal count
        count += 1
        return f":p{count - 1}"
    return _QMARK.sub(sub, sql), count


class Row(dict):
    """A result row: row["column"], row[0] and dict(row) all work, like sqlite3.Row did."""

    def __getitem__(self, key):
        if isinstance(key, int):
            return list(self.values())[key]
        return super().__getitem__(key)


def _clean(value):
    return bytes(value) if isinstance(value, memoryview) else value


class Result:
    def __init__(self, result):
        # Read every row at once, so a later query on the same connection never disturbs this result.
        self.rowcount = result.rowcount
        self._rows = [Row((k, _clean(v)) for k, v in m.items()) for m in result.mappings()] if result.returns_rows else []

    def _all(self) -> list[Row]:
        return self._rows

    @property
    def lastrowid(self):
        """The new row's id, for an INSERT ... RETURNING id."""
        row = self.fetchone()
        return row["id"] if row else None

    def fetchone(self) -> Row | None:
        rows = self._all()
        return rows[0] if rows else None

    def fetchall(self) -> list[Row]:
        return self._all()

    def __iter__(self):
        return iter(self._all())


class DB:
    """One connection, one transaction at a time."""

    def __init__(self, conn: Connection):
        self.conn = conn
        self.actor: dict = {"role": "system"}

    def execute(self, sql: str, params: tuple | list | dict = ()) -> Result:
        if isinstance(params, dict):
            return Result(self.conn.execute(text(sql), params))
        named, count = _named(sql)
        if count != len(params):
            raise ValueError(f"query expects {count} parameters, got {len(params)}")
        return Result(self.conn.execute(text(named), {f"p{i}": v for i, v in enumerate(params)}))

    @property
    def in_transaction(self) -> bool:
        return self.conn.in_transaction()

    def set_actor(self, role: str, user_id: int | None = None, station_id: str | None = None) -> None:
        """Tell Postgres who this transaction acts for; row-level security reads these settings."""
        self.actor = {"role": role, "user_id": user_id, "station_id": station_id}
        self._apply_actor()

    def _apply_actor(self) -> None:
        a = self.actor
        self.conn.execute(text("SELECT set_config('kavach.role', :r, true), set_config('kavach.user_id', :u, true), "
                               "set_config('kavach.station_id', :s, true)"),
                          {"r": a["role"], "u": str(a.get("user_id") or ""), "s": a.get("station_id") or ""})

    @contextmanager
    def acting_as(self, role: str):
        """Do one piece of work for the system rather than the signed-in person (e.g. choosing an officer for a new
        complaint means counting other officers' cases, which the survivor may not see)."""
        saved = self.actor
        self.set_actor(role)
        try:
            yield self
        finally:
            self.actor = saved
            self._apply_actor()

    def case_probe(self, case_id: str) -> str | None:
        """For a case this person cannot see: 'decoy', 'other' (someone else's) or None (no such case). No case data."""
        return self.conn.execute(text("SELECT kavach_case_probe(:c)"), {"c": case_id}).scalar()

    def commit(self) -> None:
        if self.conn.in_transaction():
            self.conn.commit()
        self._apply_actor()  # a new transaction starts; it acts for the same person

    def rollback(self) -> None:
        if self.conn.in_transaction():
            self.conn.rollback()


@contextmanager
def get_db(role: str = "system", url: str | None = None):
    """A connection with one transaction, committed on success. `role` is who the work is done for before a user is
    known: "system" for background jobs and start-up, "auth" while a request is still finding out who is calling."""
    with engine(url).connect() as conn:
        db = DB(conn)
        db.set_actor(role)
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise


def db_dep():
    """FastAPI dependency: one connection per request, committed on success.
    Always used as Depends(db_dep, scope="function"), so the commit happens before the response is sent. Otherwise a
    fast client could act on a response (e.g. verify a sign-in code) before the data behind it is saved."""
    with get_db("auth") as db:
        yield db


def check_role(url: str | None = None) -> None:
    """Row-level security means nothing if the app's database role skips it (a superuser, or BYPASSRLS).
    Outside demo mode the server refuses to start; in demo mode it warns."""
    import logging
    from .config import DEMO_MODE
    with engine(url).connect() as conn:
        name, bypass = conn.execute(text("SELECT current_user, rolsuper OR rolbypassrls FROM pg_roles WHERE rolname = current_user")).one()
    if bypass:
        message = (f"Database role {name!r} bypasses row-level security (superuser or BYPASSRLS). "
                   "Connect the API as an ordinary role; see docs/configuration.md.")
        if not DEMO_MODE:
            raise RuntimeError(message)
        logging.getLogger("kavach").warning(message)


def init_schema() -> None:
    """Bring the schema up to date (Alembic, as the table owner). Called on start-up and by the tests."""
    from .migrate import upgrade
    upgrade()
