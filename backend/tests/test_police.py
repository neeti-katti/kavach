"""Police suite (30 checks, from the Phase 4 report): allocation, need-to-know views, access isolation, accepting,
masked calls, time-boxed reveals, sealing, supervisor powers and escalation."""
from datetime import datetime, timezone

from tests.helpers import CHILD_IDENTITY, sql, user_id

NAME_REASON = "Recording her statement at the station today"


def _no_identity(text: str) -> None:
    for value in CHILD_IDENTITY:
        assert value not in text, f"identity value visible to police: {value!r}"


def _list_item(kv, token, case_id):
    return next(c for c in kv.get("/police/cases", token, expect=200).json() if c["id"] == case_id)


def _reveal(kv, token, case_id, field="name", task="record_statement", expect=201):
    return kv.post(f"/police/cases/{case_id}/reveals", {"field": field, "task": task, "reason": NAME_REASON}, token, expect=expect).json()


def _to_investigating(kv, token, case_id):
    kv.post(f"/police/cases/{case_id}/status", {"status": "investigating"}, token, expect=200)


# ---------- allocation ----------

def test_child_case_goes_to_the_child_trained_woman_officer(story):
    item = _list_item(story, story.staff("kavitha.rao"), story.ids["a"])
    assert item["officer"]["display_name"] == "Insp. Kavitha Rao"
    assert "Woman officer" in item["allocation_reason"] and "trained for child cases" in item["allocation_reason"]


def test_adult_case_goes_to_the_woman_officer_with_fewer_open_cases(story):
    item = _list_item(story, story.staff("meena.iyer"), story.ids["b"])
    assert item["officer"]["display_name"] == "SI Meena Iyer"
    assert item["allocation_reason"] == "Woman officer, 0 open cases"


def test_survivor_sees_officer_assigned(story):
    mine = {c["id"]: c for c in story.get("/survivor/complaints", story.survivor(), expect=200).json()}
    b = mine[story.ids["b"]]
    assert (b["status"], b["stage_index"]) == ("assigned", 1)
    assert b["officer"] == {"display_name": "SI Meena Iyer", "badge": "KA-4518"}
    assert b["station"] == "Bengaluru South Police Station"


# ---------- need-to-know ----------

def test_case_list_carries_no_identity(story):
    _no_identity(story.get("/police/cases", story.staff("kavitha.rao"), expect=200).text)


def test_case_sheet_carries_no_identity(story):
    sheet = story.get(f"/police/cases/{story.ids['a']}", story.staff("kavitha.rao"), expect=200)
    _no_identity(sheet.text)
    assert "[SURVIVOR_NAME]" in sheet.json()["narrative"]


# ---------- access isolation ----------

def test_another_officer_at_the_same_station_gets_not_found(story):
    r = story.get(f"/police/cases/{story.ids['a']}", story.staff("meena.iyer"), expect=404)
    assert r.json() == {"detail": "Not found"}


def test_an_officer_at_another_station_gets_not_found(story):
    story.get(f"/police/cases/{story.ids['a']}", story.staff("neha.verma"), expect=404)


def test_a_decoy_case_number_gets_not_found(story):
    story.get("/police/cases/KV-2026-MYS-0002", story.staff("arjun.patil"), expect=404)


def test_security_admin_cannot_open_case_sheets(story):
    story.get(f"/police/cases/{story.ids['a']}", story.staff("anita.desai"), expect=403)


def test_each_denial_is_logged(story):
    meena = story.staff("meena.iyer")
    story.get(f"/police/cases/{story.ids['a']}", meena, expect=404)
    rows = sql("SELECT detail FROM audit_log WHERE action = 'case_access_denied' AND actor_id = ?", (user_id("meena.iyer"),))
    assert [r["detail"] for r in rows] == [f"requested={story.ids['a']}"]


# ---------- accepting and order ----------

def test_no_reveals_before_accepting(story):
    r = _reveal(story, story.staff("meena.iyer"), story.ids["b"], expect=409)
    assert r["detail"] == "Accept the case first."


def test_stages_cannot_be_skipped(story):
    meena = story.staff("meena.iyer")
    story.post(f"/police/cases/{story.ids['b']}/accept", {}, meena, expect=200)
    r = story.post(f"/police/cases/{story.ids['b']}/status", {"status": "investigating"}, meena, expect=409)
    assert r.json()["detail"] == "That step is not next for this case."


def test_a_case_cannot_be_accepted_twice(story):
    r = story.post(f"/police/cases/{story.ids['a']}/accept", {}, story.staff("kavitha.rao"), expect=409)
    assert r.json()["detail"] == "You have already accepted this case."


# ---------- masked call ----------

def test_masked_call_returns_a_relay_number(story):
    kavitha = story.staff("kavitha.rao")
    r = story.post(f"/police/cases/{story.ids['a']}/call", {}, kavitha, expect=200)
    body = r.json()
    assert body["relay_number"].startswith("+91 80 47") and body["connected"] and body["simulated"]
    _no_identity(r.text)
    sheet = story.get(f"/police/cases/{story.ids['a']}", kavitha, expect=200).json()
    assert sheet["calls"][0]["relay_number"] == body["relay_number"]


def test_phone_can_never_be_revealed(story):
    r = _reveal(story, story.staff("kavitha.rao"), story.ids["a"], field="phone", expect=400)
    assert r["detail"] == "Contact details are never shown. Use the masked call."


# ---------- reveals ----------

def test_routine_task_opens_at_once_for_sixty_seconds(story):
    r = _reveal(story, story.staff("kavitha.rao"), story.ids["a"])
    assert r["status"] == "approved"
    left = (datetime.fromisoformat(r["expires_at"]) - datetime.now(timezone.utc)).total_seconds()
    assert 50 <= left <= 61


def test_other_task_waits_for_the_supervisor(story):
    r = _reveal(story, story.staff("kavitha.rao"), story.ids["a"], field="address", task="other")
    assert (r["status"], r["expires_at"]) == ("pending", None)


def test_only_the_requesting_officer_can_read_a_reveal(story):
    r = _reveal(story, story.staff("kavitha.rao"), story.ids["a"])
    story.get(f"/police/reveals/{r['id']}/value", story.staff("meena.iyer"), expect=404)


def test_reveal_shows_the_value_under_a_watermark(story):
    kavitha = story.staff("kavitha.rao")
    r = _reveal(story, kavitha, story.ids["a"])
    v = story.get(f"/police/reveals/{r['id']}/value", kavitha, expect=200).json()
    assert v["value"] == "Kavya Rao"
    assert v["watermark"] == "KA-4412 · Insp. Kavitha Rao"
    assert v["expires_at"] == r["expires_at"]


def test_an_expired_reveal_can_no_longer_be_read(story):
    kavitha = story.staff("kavitha.rao")
    r = _reveal(story, kavitha, story.ids["a"])
    sql("UPDATE reveals SET expires_at = '2026-01-01T00:00:00+00:00' WHERE id = ?", (r["id"],))
    v = story.get(f"/police/reveals/{r['id']}/value", kavitha, expect=403)
    assert v.json()["detail"] == "This detail is not open to you right now."
    listed = {x["id"]: x["status"] for x in story.get("/police/reveals", kavitha, expect=200).json()}
    assert listed[r["id"]] == "expired"


def test_a_second_open_request_for_the_same_detail_is_refused(story):
    kavitha = story.staff("kavitha.rao")
    _reveal(story, kavitha, story.ids["a"])
    assert _reveal(story, kavitha, story.ids["a"], expect=409)["detail"] == "You already have an open request for this detail."


# ---------- sealing ----------

def test_final_report_needs_the_investigation_stage(story):
    r = story.post(f"/police/cases/{story.ids['a']}/submit-report", {"summary": "Too early to file this report."},
                   story.staff("kavitha.rao"), expect=409)
    assert r.json()["detail"] == "Move the case to investigation before filing the report."


def test_final_report_seals_the_case(story):
    kavitha = story.staff("kavitha.rao")
    _to_investigating(story, kavitha, story.ids["a"])
    story.post(f"/police/cases/{story.ids['a']}/submit-report", {"summary": "Accused identified and arrested."}, kavitha, expect=200)
    sheet = story.get(f"/police/cases/{story.ids['a']}", kavitha, expect=200).json()
    assert sheet["sealed"] is True and sheet["status"] == "report_filed" and sheet["sealed_at"]


def test_sealing_closes_open_reveals(story):
    kavitha = story.staff("kavitha.rao")
    approved = _reveal(story, kavitha, story.ids["a"])
    pending = _reveal(story, kavitha, story.ids["a"], field="address", task="other")
    _to_investigating(story, kavitha, story.ids["a"])
    story.post(f"/police/cases/{story.ids['a']}/submit-report", {"summary": "Accused identified and arrested."}, kavitha, expect=200)
    status = {r["id"]: r["status"] for r in sql("SELECT id, status FROM reveals WHERE case_id = ?", (story.ids["a"],))}
    assert status == {approved["id"]: "expired", pending["id"]: "denied"}
    story.get(f"/police/reveals/{approved['id']}/value", kavitha, expect=409)


def test_sealing_blocks_new_reveals(story):
    kavitha = story.staff("kavitha.rao")
    _to_investigating(story, kavitha, story.ids["a"])
    story.post(f"/police/cases/{story.ids['a']}/submit-report", {"summary": "Accused identified and arrested."}, kavitha, expect=200)
    assert _reveal(story, kavitha, story.ids["a"], expect=409)["detail"] == "This case is sealed. Ask your supervisor to reopen it."


def test_report_text_is_cleaned_of_her_identity(story):
    kavitha = story.staff("kavitha.rao")
    _to_investigating(story, kavitha, story.ids["a"])
    story.post(f"/police/cases/{story.ids['a']}/submit-report",
               {"summary": "Statement of Kavya Rao recorded with her father Suresh Rao present."}, kavitha, expect=200)
    summary = story.get(f"/police/cases/{story.ids['a']}", kavitha, expect=200).json()["report_summary"]
    assert "[SURVIVOR_NAME]" in summary and "[FATHER_NAME]" in summary
    _no_identity(summary)


# ---------- supervisor powers ----------

def test_supervisor_approves_a_reveal(story):
    kavitha = story.staff("kavitha.rao")
    r = _reveal(story, kavitha, story.ids["a"], field="address", task="other")
    d = story.post(f"/police/reveals/{r['id']}/decide", {"approve": True}, story.staff("prakash.reddy"), expect=200).json()
    assert d["status"] == "approved" and d["expires_at"]
    v = story.get(f"/police/reveals/{r['id']}/value", kavitha, expect=200).json()
    assert v["value"] == "12, 4th Cross, Hosahalli Main Road"


def test_supervisor_reopens_a_sealed_case(story):
    vikram = story.staff("vikram.singh")
    story.post(f"/police/cases/{story.ids['c']}/reopen", {"reason": "New witness came forward in the market lane."}, vikram, expect=200)
    sheet = story.get(f"/police/cases/{story.ids['c']}", vikram, expect=200).json()
    assert sheet["sealed"] is False and sheet["status"] == "investigating"


def test_supervisor_reassigns_with_a_reason_and_access_moves(story):
    prakash = story.staff("prakash.reddy")
    officers = {o["display_name"]: o for o in story.get("/police/officers", prakash, expect=200).json()}
    story.post(f"/police/cases/{story.ids['a']}/reassign",
               {"officer_id": officers["SI Meena Iyer"]["id"], "reason": "Insp. Rao is on leave from tomorrow."}, prakash, expect=200)
    story.get(f"/police/cases/{story.ids['a']}", story.staff("kavitha.rao"), expect=404)
    sheet = story.get(f"/police/cases/{story.ids['a']}", story.staff("meena.iyer"), expect=200).json()
    assert sheet["officer"]["display_name"] == "SI Meena Iyer"
    assert sheet["allocation_reason"].startswith("Reassigned by supervisor:")


# ---------- escalation ----------

def test_a_case_not_accepted_in_time_counts_as_escalated(story):
    prakash = story.staff("prakash.reddy")
    assert story.get("/police/summary", prakash, expect=200).json()["escalations"] == 1
    assert _list_item(story, prakash, story.ids["b"])["escalated"] is True
    assert _list_item(story, prakash, story.ids["a"])["escalated"] is False
