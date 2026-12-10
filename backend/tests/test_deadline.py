"""The accept deadline: escalation, the "Case not accepted" alert, the supervisor's queue, late acceptance, reassignment
that skips officers who timed out, optional automatic reassignment, and the background sweeper."""
import threading
import time

from app import sweeper
from app.db import get_db
from tests.helpers import ADULT_IDENTITY, CHILD_IDENTITY, sql

PAST = "2026-01-01T00:00:00+00:00"


def run_sweep() -> dict:
    with get_db() as db:
        return sweeper.sweep(db)


def not_accepted_alerts(kv) -> list[dict]:
    return [a for a in kv.get("/security/alerts", kv.staff("anita.desai")).json() if a["kind"] == "not_accepted"]


def test_an_overdue_case_escalates_once_and_alerts_the_cyber_cell(story):
    b = story.ids["b"]
    assert run_sweep() == {"escalated": [b], "reassigned": []}
    assert run_sweep() == {"escalated": [], "reassigned": []}  # once only
    alerts = not_accepted_alerts(story)
    assert len(alerts) == 1
    a = alerts[0]
    assert (a["severity"], a["target"]) == ("medium", b)
    assert a["detail"] == (f"Case not accepted: {b} was assigned to SI Meena Iyer (KA-4518) and not accepted within 2 minutes. "
                           "Escalated to the station supervisor.")
    assert sql("SELECT case_id, officer_id FROM accept_timeouts") == [{"case_id": b, "officer_id": sql("SELECT id FROM users WHERE username='meena.iyer'")[0]["id"]}]


def test_the_alert_carries_no_survivor_details(story):
    run_sweep()
    text = str(not_accepted_alerts(story))
    for value in ADULT_IDENTITY + CHILD_IDENTITY:
        assert value not in text


def test_a_child_or_urgent_case_is_a_high_alert(story):
    kv = story
    sql("UPDATE cases SET accepted_at = NULL, status = 'assigned', escalated = 0, accept_by = ? WHERE id = ?", (PAST, kv.ids["a"]))
    run_sweep()
    high = [x for x in not_accepted_alerts(kv) if x["target"] == kv.ids["a"]]
    assert high[0]["severity"] == "high" and "(child, urgent)" in high[0]["detail"]


def test_police_screens_also_run_the_sweep(story):
    story.get("/police/summary", story.staff("prakash.reddy"))
    assert len(not_accepted_alerts(story)) == 1


def test_the_supervisor_queue_lists_overdue_cases_with_who_missed_them(story):
    q = story.get("/police/queue", story.staff("prakash.reddy")).json()
    assert [c["id"] for c in q] == [story.ids["b"]]
    assert [m["badge"] for m in q[0]["timed_out"]] == ["KA-4518"]
    assert story.get("/police/queue", story.staff("vikram.singh")).json() == []
    story.get("/police/queue", story.staff("meena.iyer"), expect=403)


def test_the_officer_can_still_accept_late_until_reassigned(story):
    b = story.ids["b"]
    run_sweep()
    story.post(f"/police/cases/{b}/accept", {}, story.staff("meena.iyer"))
    assert story.get("/police/queue", story.staff("prakash.reddy")).json() == []
    assert story.get("/police/summary", story.staff("prakash.reddy")).json()["escalations"] == 0


def test_reassignment_skips_the_officer_who_timed_out(story):
    b = story.ids["b"]
    prakash = story.staff("prakash.reddy")
    run_sweep()
    meena, rohit = (sql("SELECT id FROM users WHERE username = ?", (u,))[0]["id"] for u in ("meena.iyer", "rohit.sharma"))
    r = story.post(f"/police/cases/{b}/reassign", {"officer_id": meena, "reason": "Back to her after the deadline"}, prakash, expect=409)
    assert r.json()["detail"] == "This officer did not accept this case in time. Choose another officer."
    story.post(f"/police/cases/{b}/reassign", {"officer_id": rohit, "reason": "Meena did not accept in time"}, prakash)
    assert story.get("/police/queue", prakash).json() == []
    row = sql("SELECT assigned_officer_id, escalated, accept_by FROM cases WHERE id = ?", (b,))[0]
    assert row["assigned_officer_id"] == rohit and row["escalated"] == 0 and row["accept_by"] > PAST
    story.get(f"/police/cases/{b}", story.staff("meena.iyer"), expect=404)  # her late accept is no longer possible
    # Rohit misses it too: both are now listed and neither is offered it again.
    sql("UPDATE cases SET accept_by = ? WHERE id = ?", (PAST, b))
    run_sweep()
    q = story.get("/police/queue", prakash).json()
    assert [m["badge"] for m in q[0]["timed_out"]] == ["KA-4518", "KA-4630"]


def test_automatic_reassignment_is_off_by_default_and_never_picks_a_timed_out_officer(story, monkeypatch):
    b = story.ids["b"]
    assert run_sweep()["reassigned"] == []
    monkeypatch.setattr(sweeper, "AUTO_REASSIGN_AFTER_SECONDS", 60)
    assert run_sweep()["reassigned"] == [b]  # deadline was long ago
    row = sql("SELECT u.username, c.allocation_reason, c.escalated FROM cases c JOIN users u ON u.id = c.assigned_officer_id WHERE c.id = ?", (b,))[0]
    assert row["username"] in ("kavitha.rao", "rohit.sharma") and row["escalated"] == 0
    assert row["allocation_reason"].startswith("Reassigned automatically: KA-4518 did not accept in time.")
    assert "auto_reassigned" in {r["action"] for r in sql("SELECT action FROM audit_log")}


def test_automatic_reassignment_leaves_the_case_queued_when_nobody_else_is_eligible(story, monkeypatch):
    b = story.ids["b"]
    sql("UPDATE users SET on_duty = 0 WHERE username IN ('kavitha.rao', 'rohit.sharma')")
    monkeypatch.setattr(sweeper, "AUTO_REASSIGN_AFTER_SECONDS", 60)
    assert run_sweep() == {"escalated": [b], "reassigned": []}
    assert [c["id"] for c in story.get("/police/queue", story.staff("prakash.reddy")).json()] == [b]


def test_two_servers_sweeping_at_once_raise_one_alert(story):
    results = []
    threads = [threading.Thread(target=lambda: results.append(run_sweep())) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sum(len(r["escalated"]) for r in results) == 1
    assert len(not_accepted_alerts(story)) == 1


def test_the_background_sweeper_alerts_with_nobody_using_the_app(story):
    s = sweeper.Sweeper(interval=1)
    s.start()
    try:
        deadline = time.time() + 10
        while time.time() < deadline and not sql("SELECT 1 FROM alerts WHERE kind = 'not_accepted'"):
            time.sleep(0.2)
    finally:
        s.stop()
    assert sql("SELECT COUNT(*) AS n FROM alerts WHERE kind = 'not_accepted'") == [{"n": 1}]
