"""Real accounts: argon2id passwords, staff invites, the first security admin, survivor text-message codes,
production seeding (no demo staff; decoys for every station) and keys from the environment."""
import base64
import os

import pytest

from app import accounts, config, crypto, sms
from app.db import get_db
from tests.helpers import DEMO_PASSWORD, sql
from tests.soft_authenticator import SoftAuthenticator

GOOD_PASSWORD = "monsoon kites over the lake"


def join(kv, token: str, username: str, password: str = GOOD_PASSWORD, expect: int = 200) -> SoftAuthenticator:
    """Accept an invite the way the browser does: username and password, then set up a passkey."""
    device = SoftAuthenticator()
    step = kv.post(f"/invites/{token}/accept", {"username": username, "password": password}, None).json()
    kv.post(f"/invites/{token}/passkey", {"challenge_id": step["challenge_id"], "credential": device.create(step["options"])}, None, expect=expect)
    return device


def passkey_login(kv, username: str, device: SoftAuthenticator, password: str = GOOD_PASSWORD) -> dict:
    s = kv.post("/auth/staff/login", {"username": username, "password": password}, None).json()
    assert s["method"] == "passkey"
    return kv.post("/auth/passkeys/verify", {"challenge_id": s["challenge_id"], "credential": device.get(s["options"])}, None).json()


def invite(kv, **over) -> str:
    body = {"role": "officer", "display_name": "SI Farah Khan", "badge": "KA-4777", "gender": "F", "station_id": "BLR-S"} | over
    return kv.post("/admin/invites", body, kv.staff("anita.desai")).json()["token"]


def test_passwords_are_stored_as_argon2id(kv):
    hashes = {r["password_hash"].split("$")[1] for r in sql("SELECT password_hash FROM users WHERE username IS NOT NULL")}
    assert hashes == {"argon2id"}


def test_an_older_scrypt_hash_still_works_and_is_upgraded(kv):
    import hashlib
    import secrets
    salt = secrets.token_bytes(16)
    old = "scrypt$" + salt.hex() + "$" + hashlib.scrypt(DEMO_PASSWORD.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32).hex()
    sql("UPDATE users SET password_hash = ? WHERE username = 'meena.iyer'", (old,))
    kv.staff("meena.iyer")
    assert sql("SELECT password_hash FROM users WHERE username = 'meena.iyer'")[0]["password_hash"].startswith("$argon2id$")


def test_an_invited_officer_joins_and_signs_in(kv):
    token = invite(kv)
    seen = kv.get(f"/invites/{token}", None).json()
    assert seen == {"role": "officer", "display_name": "SI Farah Khan", "badge": "KA-4777",
                    "station": "Bengaluru South Police Station", "expires_at": seen["expires_at"], "bootstrap": False, "reenrol": False}
    assert kv.post(f"/invites/{token}/accept", {"username": "farah.khan", "password": "short"}, None, expect=400)
    weak = kv.post(f"/invites/{token}/accept", {"username": "farah.khan", "password": "farah.khan2026!"}, None, expect=400)
    assert "too easy" in weak.json()["detail"]
    device = join(kv, token, "farah.khan")
    kv.post(f"/invites/{token}/accept", {"username": "farah.k", "password": GOOD_PASSWORD}, None, expect=404)
    kv.get(f"/invites/{token}", None, expect=404)
    farah = passkey_login(kv, "farah.khan", device)
    assert farah["user"]["role"] == "officer" and farah["user"]["station"]["id"] == "BLR-S"
    states = [i["state"] for i in kv.get("/admin/invites", kv.staff("anita.desai")).json()]
    assert states == ["used"]
    assert [a for a in sql("SELECT action FROM audit_log WHERE action IN ('invite_created','account_created')")] == [
        {"action": "invite_created"}, {"action": "account_created"}]


def test_invites_store_only_a_hash_of_the_link(kv):
    token = invite(kv)
    assert token not in str(sql("SELECT * FROM invites"))


def test_only_the_security_admin_invites_and_officers_need_a_station(kv):
    body = {"role": "officer", "display_name": "SI Farah Khan"}
    kv.post("/admin/invites", body, kv.staff("prakash.reddy"), expect=403)
    kv.post("/admin/invites", body, kv.staff("kavitha.rao"), expect=403)
    kv.post("/admin/invites", body, None, expect=401)
    assert kv.post("/admin/invites", body, kv.staff("anita.desai"), expect=400).json()["detail"] == "Choose the station this person works at."
    kv.post("/admin/invites", body | {"role": "security", "station_id": "BLR-S"}, kv.staff("anita.desai"), expect=400)
    assert kv.post("/admin/invites", body | {"station_id": "BLR-S", "badge": "KA-4412"}, kv.staff("anita.desai"), expect=409)


def test_revoked_and_expired_invites_stop_working(kv):
    revoked, expired = invite(kv), invite(kv, badge="KA-4778")
    first = kv.get("/admin/invites", kv.staff("anita.desai")).json()[-1]["id"]
    kv.post(f"/admin/invites/{first}/revoke", {}, kv.staff("anita.desai"))
    kv.post(f"/admin/invites/{first}/revoke", {}, kv.staff("anita.desai"), expect=409)
    kv.get(f"/invites/{revoked}", None, expect=404)
    sql("UPDATE invites SET expires_at = '2026-01-01T00:00:00+00:00' WHERE id <> ?", (first,))
    kv.get(f"/invites/{expired}", None, expect=404)
    assert {i["state"] for i in kv.get("/admin/invites", kv.staff("anita.desai")).json()} == {"revoked", "expired"}


def test_taken_usernames_are_refused(kv):
    token = invite(kv)
    assert kv.post(f"/invites/{token}/accept", {"username": "kavitha.rao", "password": GOOD_PASSWORD}, None, expect=409)
    assert kv.post(f"/invites/{token}/accept", {"username": "Bad Name!", "password": GOOD_PASSWORD}, None, expect=400)


def test_a_new_officer_sees_no_cases_until_assigned(story):
    token = invite(story)
    farah = passkey_login(story, "farah.khan", join(story, token, "farah.khan"))["token"]
    story.beat(farah)
    assert story.get("/police/cases", farah).json() == []
    story.get(f"/police/cases/{story.ids['a']}", farah, expect=404)


def test_the_first_security_admin_link_works_once_and_only_while_there_is_none(kv):
    with get_db() as db:
        token = accounts.create_invite(db, role="security", display_name="Security admin", badge=None, gender=None,
                                       station_id=None, child_trained=False, created_by=None, purpose="bootstrap")
    kv.get(f"/invites/{token}", None, expect=404)  # Anita exists, so the bootstrap link is dead
    sql("UPDATE users SET role = 'supervisor', station_id = 'BLR-S' WHERE username = 'anita.desai'")
    assert kv.get(f"/invites/{token}", None).json()["bootstrap"] is True
    join(kv, token, "first.admin")
    assert sql("SELECT role FROM users WHERE username = 'first.admin'") == [{"role": "security"}]
    kv.get(f"/invites/{token}", None, expect=404)


def test_bootstrap_token_from_the_environment(kv, monkeypatch):
    token = "b" * 32
    monkeypatch.setattr(accounts, "BOOTSTRAP_TOKEN", token)
    sql("UPDATE users SET role = 'supervisor', station_id = 'BLR-S' WHERE username = 'anita.desai'")
    accounts.ensure_bootstrap_invite()
    accounts.ensure_bootstrap_invite()  # every start-up calls it; one invite only
    assert sql("SELECT COUNT(*) AS n FROM invites WHERE purpose = 'bootstrap'") == [{"n": 1}]
    join(kv, token, "first.admin")
    monkeypatch.setattr(accounts, "BOOTSTRAP_TOKEN", "short")
    with pytest.raises(RuntimeError):
        accounts.ensure_bootstrap_invite()


def test_survivor_codes_are_limited_per_number(kv):
    for _ in range(config.OTP_SENDS_PER_HOUR):
        kv.post("/auth/survivor/start", {"phone": "9000000002"}, None)
    r = kv.post("/auth/survivor/start", {"phone": "9000000002"}, None, expect=429)
    assert r.json()["detail"] == "Too many codes sent to this number. Please wait an hour or call the helpline."
    kv.post("/auth/survivor/start", {"phone": "9000000003"}, None)  # other numbers are unaffected


def test_without_a_text_message_provider_survivors_are_sent_to_the_helpline(kv, monkeypatch):
    monkeypatch.setattr(sms, "SMS_PROVIDER", "")
    r = kv.post("/auth/survivor/start", {"phone": "9000000002"}, None, expect=503)
    assert r.json()["detail"] == "Sign-in by text message is not available right now. Please call the helpline."
    monkeypatch.setattr(sms, "SMS_PROVIDER", "demo")
    monkeypatch.setattr(sms, "DEMO_MODE", False)  # the on-screen code never works outside demo mode
    kv.post("/auth/survivor/start", {"phone": "9000000002"}, None, expect=503)


def test_a_real_deployment_gets_no_demo_staff_but_decoys_for_every_station(kv, monkeypatch):
    from app import seed
    monkeypatch.setattr(config, "DEMO_MODE", False)
    assert seed.seed_if_empty() is False
    with get_db() as db:
        accounts.import_stations(db, [{"id": "HUB-C", "name": "Hubballi City Police Station", "city": "Hubballi",
                                       "city_code": "HUB", "pin_prefixes": "580;581"}])
    assert accounts.ensure_decoys() == 1
    assert accounts.ensure_decoys() == 0
    decoy = sql("SELECT id, is_canary FROM cases WHERE station_id = 'HUB-C'")
    assert len(decoy) == 1 and decoy[0]["is_canary"] == 1 and decoy[0]["id"].startswith("KV-2026-HUB-")
    with get_db() as db:
        with pytest.raises(ValueError):
            accounts.import_stations(db, [{"id": "X", "name": "X", "city": "X", "city_code": "xx", "pin_prefixes": "5"}])


def test_production_keys_come_only_from_the_environment(kv, monkeypatch):
    monkeypatch.setattr(crypto, "DEMO_MODE", False)
    monkeypatch.delenv("KAVACH_VAULT_KEY", raising=False)
    with pytest.raises(crypto.MissingKey, match="KAVACH_VAULT_KEY is not set"):
        crypto.load_key("vault.key")
    monkeypatch.setenv("KAVACH_VAULT_KEY", base64.b64encode(os.urandom(32)).decode())
    assert len(crypto.load_key("vault.key")) == 32
    monkeypatch.setenv("KAVACH_VAULT_KEY", base64.b64encode(os.urandom(16)).decode())
    with pytest.raises(crypto.MissingKey, match="32 bytes"):
        crypto.load_key("vault.key")
