"""Test set-up. Every run uses its own throwaway data and keys folders, never backend/data or backend/keys.

The environment is set before the app is imported, because app.config reads it at import time.
"""
import os
import shutil
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="kavach-tests-"))
os.environ.update({
    "KAVACH_DATA_DIR": str(_TMP / "data"),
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


@pytest.fixture(scope="session")
def client():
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
