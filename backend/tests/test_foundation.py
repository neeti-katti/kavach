"""Foundation suite (13 checks, from the Phase 1 report): sign-in for every role, one-time codes, sessions,
role separation, encryption at rest and the audit chain."""
import re

from app.config import DEMO_STAFF_PASSWORD
from tests.helpers import CHILD_IDENTITY, DECOY_IDENTITY, HINDI_IDENTITY, SURVIVOR_PHONE, sql


def _sign_in(kv, username):
    r = kv.post("/auth/staff/login", {"username": username, "password": DEMO_STAFF_PASSWORD}, expect=200).json()
    assert r["method"] == "authenticator" and len(r["demo_code"]) == 6
    return kv.post("/auth/verify", {"challenge_id": r["challenge_id"], "code": r["demo_code"]}, expect=200).json()["user"]


def _other_code(code: str) -> str:
    return "000000" if code != "000000" else "111111"


def test_health_responds_ok_with_security_headers(kv):
    r = kv.get("/health", expect=200)
    assert r.json() == {"status": "ok"}
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["X-Frame-Options"] == "DENY"
    assert r.headers["Referrer-Policy"] == "no-referrer"
    assert r.headers["Cache-Control"] == "no-store"


def test_officer_sign_in(kv):
    user = _sign_in(kv, "kavitha.rao")
    assert (user["role"], user["display_name"], user["badge"]) == ("officer", "Insp. Kavitha Rao", "KA-4412")
    assert user["station"]["name"] == "Bengaluru South Police Station"
    assert "password_hash" not in user


def test_supervisor_sign_in(kv):
    user = _sign_in(kv, "prakash.reddy")
    assert (user["role"], user["display_name"]) == ("supervisor", "SHO Prakash Reddy")


def test_security_admin_sign_in(kv):
    user = _sign_in(kv, "anita.desai")
    assert (user["role"], user["display_name"], user["station"]) == ("security", "Anita Desai, Cyber Cell", None)


def test_survivor_sign_in_by_phone_code(kv):
    s = kv.post("/auth/survivor/start", {"phone": SURVIVOR_PHONE}, expect=200).json()
    assert s["sent_to"] == "******0001"
    v = kv.post("/auth/verify", {"challenge_id": s["challenge_id"], "code": s["demo_code"]}, expect=200).json()
    assert v["user"]["role"] == "survivor"
    assert v["user"]["phone_masked"] == "******0001"


def test_wrong_code_is_rejected_with_attempts_left(kv):
    s = kv.post("/auth/survivor/start", {"phone": SURVIVOR_PHONE}, expect=200).json()
    r = kv.post("/auth/verify", {"challenge_id": s["challenge_id"], "code": _other_code(s["demo_code"])}, expect=400)
    assert r.json()["detail"] == "Wrong code. 4 attempts left."


def test_reusing_a_code_that_worked_is_rejected(kv):
    s = kv.post("/auth/survivor/start", {"phone": SURVIVOR_PHONE}, expect=200).json()
    body = {"challenge_id": s["challenge_id"], "code": s["demo_code"]}
    kv.post("/auth/verify", body, expect=200)
    r = kv.post("/auth/verify", body, expect=400)
    assert r.json()["detail"] == "This code has expired or was already used. Request a new one."


def test_wrong_password_and_unknown_username_look_the_same(kv):
    a = kv.post("/auth/staff/login", {"username": "kavitha.rao", "password": "not-the-password"}, expect=401).json()
    b = kv.post("/auth/staff/login", {"username": "no.such.user", "password": "not-the-password"}, expect=401).json()
    assert a == b == {"detail": "Wrong username or password."}


def test_request_without_a_session_is_rejected(kv):
    assert kv.get("/auth/me", expect=401).json()["detail"] == "Please sign in."


def test_invalid_phone_number_is_rejected(kv):
    r = kv.post("/auth/survivor/start", {"phone": "1234567890"}, expect=400)
    assert r.json()["detail"] == "Enter a 10-digit mobile number."


def test_officer_cannot_open_the_security_area(kv):
    token = kv.staff("kavitha.rao")
    assert kv.get("/security/summary", token, expect=403).json()["detail"] == "You do not have access to this."


def test_database_files_hold_no_plaintext_identity(story):
    """A copied database is unreadable: no survivor names or numbers, no decoy identities, no demo password.
    Every row of every table, as text (what a dump would hold; ciphertext shows as hex)."""
    tables = [r["tablename"] for r in sql("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")]
    blob = "\n".join(r["t"] for table in tables for r in sql(f"SELECT t::text AS t FROM {table} t")).encode("utf-8")
    assert b"KV-2026" in blob, "no case rows found"
    for value in CHILD_IDENTITY + HINDI_IDENTITY + DECOY_IDENTITY + [SURVIVOR_PHONE, DEMO_STAFF_PASSWORD]:
        raw = value.encode("utf-8")
        if value.isdigit():
            # A number only counts as a whole number: "560041" also turns up by chance inside the hex hashes of the
            # audit chain and session tokens, which is not a leak.
            found = re.search(rb"(?<![0-9A-Za-z_-])" + re.escape(raw) + rb"(?![0-9A-Za-z_-])", blob)
        else:
            found = raw in blob
        assert not found, f"plaintext found in the database: {value!r}"


def test_audit_chain_is_intact(story):
    admin = story.staff("anita.desai")
    r = story.get("/security/audit", admin, expect=200).json()
    assert r["chain_ok"] is True and r["first_bad"] is None
    assert len(r["entries"]) > 20
