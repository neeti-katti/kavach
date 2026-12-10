"""Attack suite (22 checks, from the Phase 6 report and the revised report's chapter 9): decoy cases, decoy endpoints,
honey credentials, wrong-case lock-out, request flood, the security admin's tools and the tamper-evident audit log."""
import threading

from app import audit
from app.db import get_db
from app.routes_decoys import DECOY_PATHS
from tests.helpers import ADULT_IDENTITY, CHILD_IDENTITY, DECOY_IDENTITY, HINDI_IDENTITY, sql, user_id

DECOY_CASE = "KV-2026-BLR-0003"


def _alerts(kv, kind=None):
    rows = kv.get("/security/alerts", kv.staff("anita.desai"), expect=200).json()
    return [a for a in rows if kind is None or a["kind"] == kind]


def _locked(username) -> bool:
    return bool(sql("SELECT locked FROM users WHERE username = ?", (username,))[0]["locked"])


def _raw(kv, path, ua, token=None):
    headers = {"User-Agent": ua, **({"Authorization": f"Bearer {token}"} if token else {})}
    return kv.client.get(path, headers=headers)


# ---------- decoy case ----------

def test_decoy_case_shows_only_not_found(story):
    r = story.get(f"/police/cases/{DECOY_CASE}", story.staff("rohit.sharma"), expect=404)
    assert r.json() == {"detail": "Not found"}


def test_decoy_case_raises_a_critical_alert(story):
    story.get(f"/police/cases/{DECOY_CASE}", story.staff("rohit.sharma"), expect=404)
    (alert,) = _alerts(story, "canary")
    assert (alert["severity"], alert["target"], alert["actor"]["badge"]) == ("critical", DECOY_CASE, "KA-4630")
    assert alert["detail"] == "Decoy case opened by officer KA-4630"


def test_decoy_case_locks_the_account_and_ends_every_session(story):
    first = story.staff("rohit.sharma")
    second = story.staff("rohit.sharma")
    story.get(f"/police/cases/{DECOY_CASE}", first, expect=404)
    assert _locked("rohit.sharma")
    for token in (first, second):
        assert story.get("/auth/me", token, expect=401).json()["detail"] == "Your session has ended. Please sign in again."


def test_a_locked_account_cannot_sign_in_again(story):
    story.get(f"/police/cases/{DECOY_CASE}", story.staff("rohit.sharma"), expect=404)
    r = story.post("/auth/staff/login", {"username": "rohit.sharma", "password": "kavach@123"}, expect=423)
    assert r.json()["detail"] == "This account is locked. Contact the security admin."


def test_a_survivor_opening_a_decoy_case_trips_it_too(story):
    story.get(f"/survivor/complaints/{DECOY_CASE}", story.survivor(), expect=404)
    (alert,) = _alerts(story, "canary")
    assert alert["severity"] == "critical" and alert["actor"]["role"] == "survivor"


# ---------- decoy endpoints ----------

def test_decoy_endpoint_is_refused_with_a_high_alert(story):
    r = _raw(story, "/api/admin/export-all", "attack-script/1.0")
    assert (r.status_code, r.json()) == (403, {"detail": "Access blocked."})
    (alert,) = _alerts(story, "decoy")
    assert (alert["severity"], alert["target"]) == ("high", "/api/admin/export-all")
    assert alert["detail"] == "Decoy endpoint /api/admin/export-all requested by an unauthenticated client"


def test_the_probing_client_is_blocked_from_everything_but_sign_in(story):
    _raw(story, "/api/admin/export-all", "attack-script/1.0")
    assert _raw(story, "/api/demo/accounts", "attack-script/1.0").status_code == 403
    r = story.post("/auth/staff/login", {"username": "nobody", "password": "x"}, ua="attack-script/1.0")
    assert r.status_code == 401  # sign-in still answers, so a shared connection is not locked out of work
    assert _raw(story, "/api/demo/accounts", "a-colleagues-browser/1.0").status_code == 200


def test_every_decoy_endpoint_is_a_tripwire(story):
    assert len(DECOY_PATHS) == 11
    for i, path in enumerate(DECOY_PATHS):
        assert _raw(story, path, f"probe-{i}/1.0").status_code == 403, path
    assert sorted(a["target"] for a in _alerts(story, "decoy")) == sorted(DECOY_PATHS)
    assert len(sql("SELECT key FROM blocked_clients")) == 11


def test_a_decoy_endpoint_hit_with_a_session_locks_that_account(story):
    meena = story.staff("meena.iyer")
    assert _raw(story, "/api/admin/users", "meena-script/1.0", token=meena).status_code == 403
    assert _locked("meena.iyer")
    story.get("/auth/me", meena, ua="meena-script/1.0", expect=401)


# ---------- honey credentials ----------

def test_honey_credentials_sign_straight_in_without_a_second_step(story):
    r = story.post("/auth/staff/login", {"username": "sysadmin", "password": "Kv#Admin@2024"}, expect=200).json()
    assert "token" in r and "challenge_id" not in r
    assert (r["user"]["role"], r["user"]["display_name"]) == ("supervisor", "System Administrator")


def test_honey_login_raises_a_critical_alert(story):
    story.staff_login("sysadmin", "Kv#Admin@2024")
    (alert,) = _alerts(story, "honey_login")
    assert (alert["severity"], alert["target"]) == ("critical", "sysadmin")
    decoys = story.get("/security/decoys", story.staff("anita.desai"), expect=200).json()
    assert decoys["honey_accounts"] == [{"username": "sysadmin", "planted_in": "backend/legacy/config.old.env", "hits": 1}]


def test_honey_view_is_empty(story):
    token = story.staff_login("sysadmin", "Kv#Admin@2024")["token"]
    story.beat(token)
    summary = story.get("/police/summary", token, expect=200).json()
    assert set(summary.values()) == {0}
    for path in ("/police/cases", "/police/reveals", "/police/copies", "/police/officers"):
        assert story.get(path, token, expect=200).json() == [], path


def test_every_page_the_intruder_opens_is_recorded(story):
    token = story.staff_login("sysadmin", "Kv#Admin@2024")["token"]
    story.beat(token)
    story.get("/police/cases", token, expect=200)
    story.get("/police/copies", token, expect=200)
    rows = sql("SELECT detail FROM audit_log WHERE action = 'honey_activity' AND actor_id = ?", (user_id("sysadmin"),))
    details = [r["detail"] for r in rows]
    assert "GET /api/police/cases" in details and "GET /api/police/copies" in details


def test_the_honey_account_is_never_offered_as_a_real_account(story):
    demo = story.get("/demo/accounts", expect=200).json()
    assert "sysadmin" not in [s["username"] for s in demo["staff"]]
    assert sql("SELECT is_honey, role, station_id FROM users WHERE username = 'sysadmin'") == [
        {"is_honey": 1, "role": "supervisor", "station_id": None}]


# ---------- wrong case ----------

def test_a_colleagues_case_is_not_found_and_alerted(story):
    story.get(f"/police/cases/{story.ids['a']}", story.staff("rohit.sharma"), expect=404)
    (alert,) = _alerts(story, "idor")
    assert (alert["severity"], alert["target"]) == ("medium", story.ids["a"])


def test_three_wrong_case_attempts_in_ten_minutes_lock_the_account(story):
    rohit = story.staff("rohit.sharma")
    for _ in range(3):
        story.get(f"/police/cases/{story.ids['a']}", rohit, expect=404)
    assert _locked("rohit.sharma")
    high = [a for a in _alerts(story, "idor") if a["severity"] == "high"]
    assert [a["detail"] for a in high] == ["3 wrong-case attempts in 10 minutes: account locked"]
    story.post("/auth/staff/login", {"username": "rohit.sharma", "password": "kavach@123"}, expect=423)


def test_a_case_number_that_does_not_exist_is_not_found_without_an_alert(story):
    story.get("/police/cases/KV-2026-BLR-9999", story.staff("rohit.sharma"), expect=404)
    assert _alerts(story, "idor") == []
    assert sql("SELECT COUNT(*) AS n FROM audit_log WHERE action = 'case_access_denied'")[0]["n"] == 1


# ---------- flood ----------

def test_a_flood_is_cut_off_after_300_requests_a_minute(kv):
    codes = [_raw(kv, "/api/demo/accounts", "flood-script/1.0").status_code for _ in range(305)]
    assert codes[:300] == [200] * 300
    assert codes[300:] == [429] * 5
    assert _raw(kv, "/api/demo/accounts", "flood-script/1.0").json() == {"detail": "Too many requests. Please slow down."}


def test_a_flood_raises_one_alert_not_one_per_request(kv):
    for _ in range(310):
        _raw(kv, "/api/demo/accounts", "flood-script/1.0")
    (alert,) = _alerts(kv, "rate_limit")
    assert alert["severity"] == "medium" and alert["target"] == "/api/demo/accounts"


# ---------- the security admin's tools ----------

def test_admin_resolves_alerts_unlocks_accounts_and_unblocks_clients(story):
    story.get(f"/police/cases/{DECOY_CASE}", story.staff("rohit.sharma"), expect=404)
    _raw(story, "/api/admin/export-all", "attack-script/1.0")
    admin = story.staff("anita.desai")

    alert = _alerts(story, "canary")[0]
    story.post(f"/security/alerts/{alert['id']}/resolve", {}, admin, expect=200)
    story.post(f"/security/alerts/{alert['id']}/resolve", {}, admin, expect=404)

    (locked,) = story.get("/security/locked", admin, expect=200).json()
    assert locked["locked_reason"] == f"Opened decoy case {DECOY_CASE}"
    story.post(f"/security/users/{locked['id']}/unlock", {}, admin, expect=200)
    story.staff("rohit.sharma")  # can sign in again

    (blocked,) = story.get("/security/blocked", admin, expect=200).json()
    story.post("/security/blocked/unblock", {"key": blocked["key"]}, admin, expect=200)
    assert _raw(story, "/api/demo/accounts", "attack-script/1.0").status_code == 200

    actions = {r["action"] for r in sql("SELECT action FROM audit_log WHERE actor_id = ?", (user_id("anita.desai"),))}
    assert {"alert_resolved", "account_unlocked", "client_unblocked"} <= actions


def test_security_views_carry_no_survivor_details(story):
    story.get(f"/police/cases/{DECOY_CASE}", story.staff("rohit.sharma"), expect=404)
    story.get(f"/police/cases/{story.ids['a']}", story.staff("meena.iyer"), expect=404)
    _raw(story, "/api/v1/victims", "attack-script/1.0")
    admin = story.staff("anita.desai")
    text = "".join(story.get(p, admin, expect=200).text for p in
                   ("/security/summary", "/security/alerts", "/security/locked", "/security/blocked", "/security/decoys", "/security/audit"))
    for value in CHILD_IDENTITY + ADULT_IDENTITY + HINDI_IDENTITY + DECOY_IDENTITY:
        assert value not in text, f"survivor detail in a security view: {value!r}"


# ---------- tamper-evident audit log ----------

def test_audit_chain_survives_concurrent_writes_and_catches_tampering(story):
    def writer():
        for _ in range(25):
            with get_db() as db:
                audit.log(db, "concurrency_test")

    threads = [threading.Thread(target=writer) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    admin = story.staff("anita.desai")
    summary = story.get("/security/summary", admin, expect=200).json()
    assert summary["audit_chain_ok"] is True
    assert sql("SELECT COUNT(*) AS n FROM audit_log WHERE action = 'concurrency_test'")[0]["n"] == 200

    # Attack #7: someone with database access edits one entry. The chain check names the first broken entry.
    sql("UPDATE audit_log SET detail = 'nothing to see here' WHERE id = 5")
    summary = story.get("/security/summary", admin, expect=200).json()
    assert (summary["audit_chain_ok"], summary["audit_first_bad"]) == (False, 5)
