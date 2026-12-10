"""Test set-up. Every run uses a throwaway keys folder and the kavach_test database (emptied at the start of the run
and before every test), never the development database or backend/keys.

Needs the local Postgres: `docker compose up -d db` (from the repository root). Point KAVACH_TEST_DATABASE_URL and
KAVACH_TEST_OWNER_URL elsewhere to use another server; the database named there is wiped.

The environment is set before the app is imported, because app.config reads it at import time.
"""
import os
import shutil
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="kavach-tests-"))
_APP_URL = os.environ.get("KAVACH_TEST_DATABASE_URL", "postgresql+psycopg://kavach_app:kavach_app_dev@localhost:5433/kavach_test")
_OWNER_URL = os.environ.get("KAVACH_TEST_OWNER_URL", "postgresql+psycopg://kavach_owner:kavach_owner_dev@localhost:5433/kavach_test")
for _key in ("KAVACH_VAULT_KEY", "KAVACH_LOOKUP_KEY", "KAVACH_EVIDENCE_KEY"):
    os.environ.pop(_key, None)
os.environ.update({
    "DATABASE_URL": _APP_URL,
    "MIGRATION_DATABASE_URL": _OWNER_URL,
    "ARGON2_MEMORY_KIB": "1024",  # fast hashing for tests only (production default: 64 MiB, 3 passes)
    "ARGON2_TIME_COST": "1",
    "SWEEP_INTERVAL_SECONDS": "0",  # tests run sweeps themselves, so timing never races a background thread
    "KAVACH_KEYS_DIR": str(_TMP / "keys"),
    "KAVACH_DEMO_MODE": "1",
    "KAVACH_LOAD_DEMO": "0",
    "KAVACH_FRONTEND_DIST": str(_TMP / "no-web-app"),
})

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import camera, security  # noqa: E402
from app.main import app  # noqa: E402
from app.seed import reset_in_place  # noqa: E402
from tests.helpers import Kavach  # noqa: E402


def _empty_database() -> None:
    """Drop everything, so each run also proves the migrations build the schema from nothing."""
    from sqlalchemy import create_engine
    engine = create_engine(_OWNER_URL)
    with engine.begin() as conn:
        conn.exec_driver_sql("DROP SCHEMA public CASCADE")
        conn.exec_driver_sql("CREATE SCHEMA public")
    engine.dispose()


@pytest.fixture(scope="session")
def client():
    _empty_database()
    with TestClient(app) as c:
        yield c
    shutil.rmtree(_TMP, ignore_errors=True)


def _clear_memory() -> None:
    """The rate limiter and camera heartbeats live in memory; each test starts with none."""
    with security.limiter.lock:
        security.limiter.hits.clear()
        security.limiter.alerted.clear()
    with camera._lock:
        camera._beats.clear()
        camera._last_alert.clear()


@pytest.fixture
def kv(client) -> Kavach:
    """A freshly seeded system: stations, staff, decoys, the honey account. No complaints."""
    reset_in_place()
    _clear_memory()
    return Kavach(client)


@pytest.fixture
def story(kv) -> Kavach:
    """The demo story (three complaints in their demo states), loaded through the API like `python -m app.demo`."""
    kv.load_story()
    return kv
