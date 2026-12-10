"""Passkeys for staff: set-up during the invite, sign-in, user verification, counter checks, recovery for a lost
device, and the accounts that stay without one (demo staff in demo mode, the honey account)."""
from app import config, routes_auth
from tests.helpers import sql
from tests.soft_authenticator import SoftAuthenticator
from tests.test_accounts import GOOD_PASSWORD, invite, join, passkey_login


def test_an_invited_account_exists_only_once_its_passkey_is_set_up(kv):
    token = invite(kv)
    kv.post(f"/invites/{token}/accept", {"username": "farah.khan", "password": GOOD_PASSWORD}, None)
    assert sql("SELECT 1 FROM users WHERE username = 'farah.khan'") == []  # no passkey yet, no account
    assert kv.get(f"/invites/{token}", None).json()["display_name"] == "SI Farah Khan"  # the link still works
    join(kv, token, "farah.khan")
    assert sql("SELECT COUNT(*) AS n FROM passkeys p JOIN users u ON u.id = p.user_id WHERE u.username = 'farah.khan'") == [{"n": 1}]


def test_staff_with_a_passkey_sign_in_with_it_and_not_a_code(kv):
    device = join(kv, invite(kv), "farah.khan")
    s = kv.post("/auth/staff/login", {"username": "farah.khan", "password": GOOD_PASSWORD}, None).json()
    assert s["method"] == "passkey" and "demo_code" not in s
    assert s["options"]["userVerification"] == "required"
    session = kv.post("/auth/passkeys/verify", {"challenge_id": s["challenge_id"], "credential": device.get(s["options"])}, None).json()
    assert session["user"]["display_name"] == "SI Farah Khan"
    kv.post("/auth/passkeys/verify", {"challenge_id": s["challenge_id"], "credential": device.get(s["options"])}, None, expect=400)  # used once


def test_set_up_requires_a_platform_passkey_with_user_verification(kv):
    token = invite(kv)
    step = kv.post(f"/invites/{token}/accept", {"username": "farah.khan", "password": GOOD_PASSWORD}, None).json()
    sel = step["options"]["authenticatorSelection"]
    assert sel["authenticatorAttachment"] == "platform" and sel["userVerification"] == "required"
    no_pin = SoftAuthenticator(user_verified=False)  # a key that did not check fingerprint, face or PIN
    kv.post(f"/invites/{token}/passkey", {"challenge_id": step["challenge_id"], "credential": no_pin.create(step["options"])}, None, expect=400)
    assert sql("SELECT 1 FROM users WHERE username = 'farah.khan'") == []


def test_sign_in_without_user_verification_is_refused(kv):
    device = join(kv, invite(kv), "farah.khan")
    device.user_verified = False
    s = kv.post("/auth/staff/login", {"username": "farah.khan", "password": GOOD_PASSWORD}, None).json()
    kv.post("/auth/passkeys/verify", {"challenge_id": s["challenge_id"], "credential": device.get(s["options"])}, None, expect=401)


def test_a_passkey_from_another_origin_or_another_person_is_refused(kv):
    device = join(kv, invite(kv), "farah.khan")
    other = join(kv, invite(kv, badge="KA-4778", display_name="SI Ravi Das", gender="M"), "ravi.das")
    s = kv.post("/auth/staff/login", {"username": "farah.khan", "password": GOOD_PASSWORD}, None).json()
    kv.post("/auth/passkeys/verify", {"challenge_id": s["challenge_id"], "credential": device.get(s["options"], origin="https://evil.example")}, None, expect=401)
    s = kv.post("/auth/staff/login", {"username": "farah.khan", "password": GOOD_PASSWORD}, None).json()
    r = kv.post("/auth/passkeys/verify", {"challenge_id": s["challenge_id"], "credential": other.get(s["options"])}, None, expect=401)
    assert r.json()["detail"] == "This passkey is not registered for this account."


def test_a_counter_that_goes_backwards_is_refused_and_raises_an_alert(kv):
    device = join(kv, invite(kv), "farah.khan")
    passkey_login(kv, "farah.khan", device)
    passkey_login(kv, "farah.khan", device)
    s = kv.post("/auth/staff/login", {"username": "farah.khan", "password": GOOD_PASSWORD}, None).json()
    replay = device.get(s["options"], counter=2)  # a copy of the passkey, behind the real one
    r = kv.post("/auth/passkeys/verify", {"challenge_id": s["challenge_id"], "credential": replay}, None, expect=401)
    assert r.json()["detail"] == "This passkey was refused. Contact the security admin."
    alerts = kv.get("/security/alerts", kv.staff("anita.desai")).json()
    assert [(a["kind"], a["severity"]) for a in alerts] == [("passkey", "high")]
    assert "possible copied passkey" in alerts[0]["detail"]


def test_a_lost_device_is_replaced_through_a_re_enrolment_link(kv):
    lost = join(kv, invite(kv), "farah.khan")
    session = passkey_login(kv, "farah.khan", lost)["token"]
    uid = sql("SELECT id FROM users WHERE username = 'farah.khan'")[0]["id"]
    kv.post(f"/admin/staff/{uid}/reenrol", {}, kv.staff("meena.iyer"), expect=403)
    token = kv.post(f"/admin/staff/{uid}/reenrol", {}, kv.staff("anita.desai")).json()["token"]
    assert kv.get(f"/invites/{token}", None).json()["reenrol"] is True
    new = SoftAuthenticator()
    step = kv.post(f"/invites/{token}/accept", {}, None).json()
    assert kv.post(f"/invites/{token}/passkey", {"challenge_id": step["challenge_id"], "credential": new.create(step["options"])}, None).json() == {
        "ok": True, "username": "farah.khan"}
    kv.get("/auth/me", session, expect=401)  # sessions on the lost device ended
    s = kv.post("/auth/staff/login", {"username": "farah.khan", "password": GOOD_PASSWORD}, None).json()
    kv.post("/auth/passkeys/verify", {"challenge_id": s["challenge_id"], "credential": lost.get(s["options"])}, None, expect=401)
    passkey_login(kv, "farah.khan", new)
    kv.get(f"/invites/{token}", None, expect=404)
    assert {"passkey_reenrolled"} <= {r["action"] for r in sql("SELECT action FROM audit_log")}


def test_a_new_re_enrolment_link_cancels_the_previous_one(kv):
    join(kv, invite(kv), "farah.khan")
    uid = sql("SELECT id FROM users WHERE username = 'farah.khan'")[0]["id"]
    first = kv.post(f"/admin/staff/{uid}/reenrol", {}, kv.staff("anita.desai")).json()["token"]
    kv.post(f"/admin/staff/{uid}/reenrol", {}, kv.staff("anita.desai"))
    kv.get(f"/invites/{first}", None, expect=404)


def test_signed_in_staff_can_add_a_passkey_and_then_must_use_it(kv):
    token = kv.staff("kavitha.rao")
    device = SoftAuthenticator()
    step = kv.post("/auth/passkeys/options", {}, token).json()
    kv.post("/auth/passkeys", {"challenge_id": step["challenge_id"], "credential": device.create(step["options"])}, token)
    assert len(kv.get("/auth/passkeys", token).json()) == 1
    s = kv.post("/auth/staff/login", {"username": "kavitha.rao", "password": "kavach@123"}, None).json()
    assert s["method"] == "passkey" and "demo_code" not in s  # the on-screen code is gone for her


def test_demo_staff_without_a_passkey_keep_the_on_screen_code_only_in_demo_mode(kv, monkeypatch):
    s = kv.post("/auth/staff/login", {"username": "meena.iyer", "password": "kavach@123"}, None).json()
    assert s["method"] == "code" and len(s["demo_code"]) == 6
    monkeypatch.setattr(routes_auth, "DEMO_MODE", False)
    r = kv.post("/auth/staff/login", {"username": "meena.iyer", "password": "kavach@123"}, None, expect=403)
    assert r.json()["detail"] == "This account has no passkey yet. Ask your security admin for a set-up link."


def test_the_honey_account_still_signs_straight_in_without_a_passkey(kv):
    r = kv.post("/auth/staff/login", {"username": "sysadmin", "password": "Kv#Admin@2024"}, None).json()
    assert r["token"] and r["user"]["display_name"] == "System Administrator"
    kv.post("/auth/passkeys/options", {}, r["token"], expect=403)


def test_settings_come_from_public_url():
    assert config.WEBAUTHN_RP_ID == "localhost"
    assert config.WEBAUTHN_ORIGINS == ["http://localhost:5173"]
