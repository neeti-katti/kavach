"""Small client for driving the Kavach API in tests, plus the synthetic values the suites look for."""
import hashlib

from app.config import MIGRATION_DATABASE_URL
from app.db import get_db
from app.demo import ADULT, CHILD, HINDI

DEMO_PASSWORD = "kavach@123"
SURVIVOR_PHONE = "9000000001"
UA = "kavach-tests/1.0"

# Identity values from the demo story. None of these may appear where police, the public or security can read them.
CHILD_IDENTITY = ["Kavya Rao", "Kavya", "Suresh Rao", "Lata Rao", "9876543210", "4th Cross", "Hosahalli Main Road",
                  "Government High School", "560041"]
ADULT_IDENTITY = ["Meera Kulkarni", "Meera", "Sunita Kulkarni", "9123456780", "5th Main Road"]
HINDI_IDENTITY = ["पूजा शर्मा", "पूजा", "रमेश शर्मा", "9811122233", "9812345670", "बी-41", "देव नगर"]
# Seeded decoy cases carry realistic identities in the vault; these must never show up anywhere either.
DECOY_IDENTITY = ["Pooja Nair", "Divya Shetty", "Kavya Urs", "Ananya Gowda", "Ritu Malhotra", "9000000913", "9000000927"]


def token_key(token: str) -> str:
    """How the camera guard keys a session in memory."""
    return hashlib.sha256(token.encode()).hexdigest()


def sql(query: str, params: tuple = ()) -> list[dict]:
    """Run SQL against the test database as the table owner (for setting up states the API cannot reach, like an
    expired timer, or for tampering with the audit log, which the app's own role cannot do)."""
    with get_db(url=MIGRATION_DATABASE_URL) as db:
        return [dict(r) for r in db.execute(query, params).fetchall()]


def user_id(username: str) -> int:
    return sql("SELECT id FROM users WHERE username = ?", (username,))[0]["id"]


class Kavach:
    def __init__(self, client):
        self.client = client
        self.ids: dict[str, str] = {}

    # ---------- raw calls ----------
    def req(self, method: str, path: str, body=None, token: str | None = None, ua: str = UA, expect: int | None = None):
        headers = {"User-Agent": ua}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        r = self.client.request(method, "/api" + path, json=body, headers=headers)
        if expect is not None:
            assert r.status_code == expect, f"{method} {path}: expected {expect}, got {r.status_code} {r.text[:300]}"
        return r

    def get(self, path: str, token: str | None = None, **kw):
        return self.req("GET", path, token=token, **kw)

    def post(self, path: str, body=None, token: str | None = None, **kw):
        return self.req("POST", path, body if body is not None else {}, token=token, **kw)

    # ---------- sign-in ----------
    def staff_login(self, username: str, password: str = DEMO_PASSWORD, ua: str = UA) -> dict:
        r = self.post("/auth/staff/login", {"username": username, "password": password}, ua=ua, expect=200).json()
        if "token" in r:  # honey credentials skip the second step
            return r
        return self.post("/auth/verify", {"challenge_id": r["challenge_id"], "code": r["demo_code"]}, ua=ua, expect=200).json()

    def staff(self, username: str, camera: bool = True, ua: str = UA) -> str:
        """Signs in a staff member; police roles also report their camera on, as the browser does."""
        v = self.staff_login(username, ua=ua)
        if camera and v["user"]["role"] in ("officer", "supervisor"):
            self.beat(v["token"], ua=ua)
        return v["token"]

    def survivor(self, phone: str = SURVIVOR_PHONE) -> str:
        s = self.post("/auth/survivor/start", {"phone": phone}, expect=200).json()
        return self.post("/auth/verify", {"challenge_id": s["challenge_id"], "code": s["demo_code"]}, expect=200).json()["token"]

    def beat(self, token: str, ua: str = UA) -> None:
        self.post("/police/camera/heartbeat", {"detector": "ready"}, token, ua=ua, expect=200)

    # ---------- the demo story ----------
    def load_story(self) -> None:
        """Same steps as app.demo.main, through this client: A accepted, B escalated, C sealed with a public copy."""
        s = self.survivor()
        a = self.post("/survivor/complaints", CHILD, s, expect=201).json()["id"]
        b = self.post("/survivor/complaints", ADULT, s, expect=201).json()["id"]
        c = self.post("/survivor/complaints", HINDI, s, expect=201).json()["id"]

        kavitha = self.staff("kavitha.rao")
        self.post(f"/police/cases/{a}/accept", {}, kavitha, expect=200)
        self.post(f"/police/cases/{a}/status", {"status": "statement_scheduled"}, kavitha, expect=200)

        neha = self.staff("neha.verma")
        self.post(f"/police/cases/{c}/accept", {}, neha, expect=200)
        self.post(f"/police/cases/{c}/status", {"status": "statement_scheduled"}, neha, expect=200)
        self.post(f"/police/cases/{c}/status", {"status": "investigating"}, neha, expect=200)
        self.post(f"/police/cases/{c}/submit-report", {"summary": "Statement recorded with her father present. CCTV from the market "
                  "lane identified the accused, who was arrested on 13 October."}, neha, expect=200)
        copy = self.post(f"/police/cases/{c}/copies", {"profile": "public"}, neha, expect=201).json()
        self.post(f"/police/copies/{copy['id']}/decide", {"approve": True}, self.staff("vikram.singh"), expect=200)

        sql("UPDATE cases SET accept_by = '2026-01-01T00:00:00+00:00' WHERE id = ?", (b,))  # nobody accepted B in time
        self.ids = {"a": a, "b": b, "c": c, "copy_c": copy["id"]}
