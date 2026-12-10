"""Transferring a case mid-investigation: the old officer is locked out at once, live and pending reveal requests move
with their clocks unchanged, the watermark names the new officer, the new officer gets an accept window and a
category-and-area view until she accepts, sealed cases cannot move, and everyone sees a clear handover record."""
from datetime import datetime, timezone

from tests.helpers import CHILD_IDENTITY, sql, user_id

REASON = "Taking the statement needs an officer on the day shift"


def reveal(kv, case_id, token, field="name", task="record_statement"):
    return kv.post(f"/police/cases/{case_id}/reveals", {"field": field, "task": task, "reason": "Needed to record her statement today"}, token).json()


def seconds_left(reveal_id: int) -> int:
    exp = sql("SELECT expires_at FROM reveals WHERE id = ?", (reveal_id,))[0]["expires_at"]
    return int((datetime.fromisoformat(exp) - datetime.now(timezone.utc)).total_seconds())


def transfer(kv, case_id, to="meena.iyer", by="prakash.reddy", expect=200):
    return kv.post(f"/police/cases/{case_id}/transfer", {"officer_id": user_id(to), "reason": REASON}, kv.staff(by), expect=expect).json()


def test_the_old_officer_is_locked_out_at_once(story):
    a = story.ids["a"]
    kavitha = story.staff("kavitha.rao")
    rv = reveal(story, a, kavitha)
    story.get(f"/police/reveals/{rv['id']}/value", kavitha)  # an open reveal view
    transfer(story, a)
    story.get(f"/police/cases/{a}", kavitha, expect=404)
    story.get(f"/police/reveals/{rv['id']}/value", kavitha, expect=404)
    story.post(f"/police/cases/{a}/call", {}, kavitha, expect=404)
    assert a not in [c["id"] for c in story.get("/police/cases", kavitha).json()]


def test_an_open_reveal_moves_with_its_time_left_and_the_new_watermark(story):
    a = story.ids["a"]
    rv = reveal(story, a, story.staff("kavitha.rao"))
    sql("UPDATE reveals SET expires_at = ? WHERE id = ?",  # 40 seconds left at the moment of transfer
        (datetime.fromtimestamp(datetime.now(timezone.utc).timestamp() + 40, timezone.utc).isoformat(timespec="seconds"), rv["id"]))
    before = sql("SELECT expires_at FROM reveals WHERE id = ?", (rv["id"],))[0]["expires_at"]
    out = transfer(story, a)
    assert [(m["field"], m["status"]) for m in out["moved"]] == [("name", "approved")]
    assert 35 <= out["moved"][0]["seconds_left"] <= 40
    assert sql("SELECT expires_at, officer_id FROM reveals WHERE id = ?", (rv["id"],))[0] == {"expires_at": before, "officer_id": user_id("meena.iyer")}
    meena = story.staff("meena.iyer")
    story.get(f"/police/reveals/{rv['id']}/value", meena, expect=409)  # not until she accepts
    story.post(f"/police/cases/{a}/accept", {}, meena)
    v = story.get(f"/police/reveals/{rv['id']}/value", meena).json()
    assert v["value"] == "Kavya Rao" and v["watermark"] == "KA-4518 · SI Meena Iyer" and v["expires_at"] == before
    assert seconds_left(rv["id"]) <= 40  # not extended, not reset


def test_pending_requests_move_and_the_supervisor_can_still_decide_them(story):
    a = story.ids["a"]
    pending = reveal(story, a, story.staff("kavitha.rao"), field="address", task="other")
    assert pending["status"] == "pending"
    out = transfer(story, a)
    assert [(m["field"], m["status"], m["seconds_left"]) for m in out["moved"]] == [("address", "pending", None)]
    story.post(f"/police/reveals/{pending['id']}/decide", {"approve": True}, story.staff("prakash.reddy"))
    meena = story.staff("meena.iyer")
    story.post(f"/police/cases/{a}/accept", {}, meena)
    assert story.get(f"/police/reveals/{pending['id']}/value", meena).json()["value"] == "12, 4th Cross, Hosahalli Main Road"


def test_a_handed_over_reveal_keeps_running_and_can_expire_before_she_accepts(story):
    a = story.ids["a"]
    rv = reveal(story, a, story.staff("kavitha.rao"))
    transfer(story, a)
    sql("UPDATE reveals SET expires_at = '2026-01-01T00:00:00+00:00' WHERE id = ?", (rv["id"],))  # time ran out meanwhile
    meena = story.staff("meena.iyer")
    story.post(f"/police/cases/{a}/accept", {}, meena)
    story.get(f"/police/reveals/{rv['id']}/value", meena, expect=403)


def test_only_live_grants_and_pending_requests_move(story):
    a = story.ids["a"]
    kavitha = story.staff("kavitha.rao")
    done = reveal(story, a, kavitha, field="age")
    sql("UPDATE reveals SET status = 'expired' WHERE id = ?", (done["id"],))  # she viewed it earlier; it is over
    out = transfer(story, a)
    assert out["moved"] == []
    assert sql("SELECT officer_id FROM reveals WHERE id = ?", (done["id"],))[0]["officer_id"] == user_id("kavitha.rao")


def test_the_case_keeps_its_stage_and_the_new_officer_has_an_accept_window(story):
    a = story.ids["a"]
    transfer(story, a)
    row = sql("SELECT status, accepted_at, accept_by, escalated FROM cases WHERE id = ?", (a,))[0]
    assert row["status"] == "statement_scheduled" and row["accepted_at"] is None and row["escalated"] == 0
    assert row["accept_by"] > datetime.now(timezone.utc).isoformat(timespec="seconds")
    # Missing that window escalates as usual.
    from tests.test_deadline import run_sweep
    sql("UPDATE cases SET accept_by = '2026-01-01T00:00:00+00:00' WHERE id = ?", (a,))
    assert a in run_sweep()["escalated"]


def test_before_accepting_the_new_officer_sees_category_and_area_only(story):
    a = story.ids["a"]
    reveal(story, a, story.staff("kavitha.rao"))
    transfer(story, a)
    meena = story.staff("meena.iyer")
    sheet = story.get(f"/police/cases/{a}", meena).json()
    assert sheet["pre_accept"] is True and sheet["category"] == "child_victim" and sheet["area"]
    for hidden in ("narrative", "incident", "accused", "revealable", "timeline", "calls", "report_summary"):
        assert hidden not in sheet
    assert [r["field"] for r in sheet["reveals"]] == ["name"]  # the running clock is visible
    story.post(f"/police/cases/{a}/call", {}, meena, expect=409)
    story.post(f"/police/cases/{a}/accept", {}, meena)
    assert story.get(f"/police/cases/{a}", meena).json()["narrative"]


def test_the_new_officer_sees_a_handover_banner(story):
    a = story.ids["a"]
    reveal(story, a, story.staff("kavitha.rao"))
    transfer(story, a)
    h = story.get(f"/police/cases/{a}", story.staff("meena.iyer")).json()["handover"]
    assert h["from"]["badge"] == "KA-4412" and h["to"]["badge"] == "KA-4518"
    assert h["by"] == {"display_name": "SHO Prakash Reddy", "badge": "KA-1001"} and h["by_role"] == "supervisor"
    assert h["reason"] == f"Transferred by supervisor: {REASON}"
    assert [m["field"] for m in h["moved"]] == ["name"]


def test_the_audit_log_has_a_clear_handover_record(story):
    a = story.ids["a"]
    rv = reveal(story, a, story.staff("kavitha.rao"))
    transfer(story, a)
    row = sql("SELECT detail FROM audit_log WHERE action = 'case_transferred'")[0]["detail"]
    assert row.startswith("from=KA-4412 to=KA-4518 by=supervisor reveals_moved=[")
    assert f"#{rv['id']} name " in row and "s left" in row


def test_sealed_cases_cannot_be_transferred_until_reopened(story):
    c = story.ids["c"]
    r = story.post(f"/police/cases/{c}/transfer", {"officer_id": user_id("neha.verma"), "reason": REASON}, story.staff("vikram.singh"), expect=409)
    assert r.json()["detail"] == "This case is sealed. Reopen it before transferring it."
    r = story.post(f"/security/cases/{c}/transfer", {"officer_id": user_id("neha.verma"), "reason": REASON}, story.staff("anita.desai"), expect=409)
    assert r.json()["detail"] == "This case is sealed. Reopen it before transferring it."


def test_transfers_stay_within_the_station_and_need_a_new_officer(story):
    a = story.ids["a"]
    transfer(story, a, to="neha.verma", expect=400)
    assert transfer(story, a, to="kavitha.rao", expect=409)["detail"] == "This officer already has the case."
    story.post(f"/police/cases/{a}/transfer", {"officer_id": user_id("meena.iyer"), "reason": "short"}, story.staff("prakash.reddy"), expect=422)
    story.post(f"/police/cases/{a}/transfer", {"officer_id": user_id("meena.iyer"), "reason": REASON}, story.staff("kavitha.rao"), expect=403)
    story.post(f"/police/cases/{a}/transfer", {"officer_id": user_id("meena.iyer"), "reason": REASON}, story.staff("vikram.singh"), expect=404)


def test_the_cyber_cell_can_transfer_without_seeing_case_details(story):
    a = story.ids["a"]
    anita = story.staff("anita.desai")
    opts = story.get(f"/security/cases/{a}/transfer", anita).json()
    assert opts["station"]["id"] == "BLR-S" and opts["officer"]["badge"] == "KA-4412"
    assert {o["badge"] for o in opts["officers"]} == {"KA-4412", "KA-4518", "KA-4630"}
    for value in CHILD_IDENTITY:
        assert value not in str(opts)
    out = story.post(f"/security/cases/{a}/transfer", {"officer_id": user_id("rohit.sharma"), "reason": REASON}, anita).json()
    assert out["to"]["badge"] == "KA-4630"
    assert sql("SELECT by_role FROM handovers") == [{"by_role": "security"}]
    story.get("/security/cases/KV-2026-BLR-0003/transfer", anita, expect=404)  # decoys are not real cases
    story.get(f"/security/cases/{a}/transfer", story.staff("prakash.reddy"), expect=403)


def test_the_survivor_sees_her_new_officer(story):
    a = story.ids["a"]
    transfer(story, a)
    mine = story.get(f"/survivor/complaints/{a}", story.survivor()).json()
    assert mine["officer"] == {"display_name": "SI Meena Iyer", "badge": "KA-4518"}
    assert mine["officer_changed_at"]
    assert "reason" not in str(mine).lower()


def test_the_old_officer_opening_an_old_link_is_recorded_but_not_an_alarm(story):
    a = story.ids["a"]
    transfer(story, a)
    kavitha = story.staff("kavitha.rao")
    for _ in range(4):  # three wrong-case attempts would normally lock the account
        story.get(f"/police/cases/{a}", kavitha, expect=404)
    assert story.get("/auth/me", kavitha).status_code == 200
    assert sql("SELECT COUNT(*) AS n FROM alerts WHERE kind = 'idor'") == [{"n": 0}]
    assert sql("SELECT COUNT(*) AS n FROM audit_log WHERE action = 'case_access_denied'") == [{"n": 4}]
