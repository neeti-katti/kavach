"""Redaction suite (21 checks): name-only redaction vs the six-layer engine, the risk-based
release gate, access to copies, the supervisor review path and blocked copies. (The printed-PDF check needs a real
browser and lives in frontend/e2e.)"""
import json

import pytest

from app.redaction import apply, build_context, detect
from app.routes_copies import _gate, _missing
from tests.helpers import ADULT_IDENTITY, CHILD_IDENTITY, HINDI_IDENTITY, sql, user_id


def _preview(kv, token, case_id, profile="public"):
    return kv.post(f"/police/cases/{case_id}/copies/preview", {"profile": profile}, token, expect=200)


def _none_of(values, text):
    for value in values:
        assert value not in text, f"identity value in a copy: {value!r}"


def _redact(text: str) -> tuple[str, list]:
    ctx = build_context({}, None)  # nothing typed into the form: only the rules can find identifiers
    out = apply(text, detect(text, ctx))
    return out, detect(out, ctx)


def _insert_copy(case_id: str, status: str, score: int, author: str) -> int:
    body = {"header": [["Case number", case_id]], "sections": [{"key": "complaint", "label": "Complaint", "text": "SECRET TEXT"}],
            "findings": [{"kind": "place", "label": "Village or locality", "points": 3, "count": 1}], "applied": []}
    sql("INSERT INTO public_copies(case_id, profile, risk_score, status, body, created_by, created_at) VALUES (?,?,?,?,?,?,?)",
        (case_id, "public", score, status, json.dumps(body), user_id(author), "2026-12-10T00:00:00+00:00"))
    return sql("SELECT MAX(id) AS id FROM public_copies")[0]["id"]


# ---------- name-only vs Kavach ----------

# Pinned to today's demo story. The Phase 5 report shows 24 for the adult case: that was measured on older test data,
# before Phase 7 rewrote the adult complaint; on the current story the name-only score is 21.
# Only the child's form is complete: the two adults' copies score 0 but still need a supervisor.
@pytest.mark.parametrize("case, officer, naive_score, gate", [("a", "kavitha.rao", 45, "released"), ("b", "meena.iyer", 21, "needs_review"),
                                                              ("c", "neha.verma", 27, "needs_review")],
                         ids=["child-bengaluru", "adult-bengaluru", "hindi-delhi"])
def test_name_only_is_blocked_and_kavach_scores_zero(story, case, officer, naive_score, gate):
    p = _preview(story, story.staff(officer), story.ids[case]).json()
    assert (p["naive"]["score"], p["naive"]["decision"]) == (naive_score, "blocked")
    assert (p["kavach"]["score"], p["kavach"]["decision"]) == (0, gate)
    assert p["kavach"]["redactions"] > 0


def test_preview_carries_no_identity_and_leaks_only_as_labels(story):
    r = _preview(story, story.staff("kavitha.rao"), story.ids["a"])
    _none_of(CHILD_IDENTITY, r.text)
    assert "{{LEAK:" in r.text


def test_stored_copy_carries_no_identity(story):
    kavitha = story.staff("kavitha.rao")
    created = story.post(f"/police/cases/{story.ids['a']}/copies", {"profile": "public"}, kavitha, expect=201).json()
    assert created["status"] == "released" and created["risk_score"] == 0
    r = story.get(f"/police/copies/{created['id']}", kavitha, expect=200)
    assert r.json()["header"][-1] == ["Survivor", "Survivor A, a minor"]
    _none_of(CHILD_IDENTITY, r.text)
    _none_of(CHILD_IDENTITY, sql("SELECT body FROM public_copies WHERE id = ?", (created["id"],))[0]["body"])


def test_released_hindi_copy_carries_no_identity(story):
    r = story.get(f"/police/copies/{story.ids['copy_c']}", story.staff("neha.verma"), expect=200)
    assert r.json()["status"] == "released"
    _none_of(HINDI_IDENTITY + ADULT_IDENTITY, r.text)


# ---------- the engine on other phrasings (no form details) ----------

def test_relative_with_a_name_becomes_a_relative():
    out, residual = _redact("Her uncle Ravi Kumar followed her home.")
    assert out == "a relative followed her home." and residual == []


def test_parents_occupation_and_titled_names_are_removed():
    out, residual = _redact("My father is a tailor near the market. Mr. Prakash Shetty saw it happen.")
    assert "tailor" not in out and "[OCCUPATION]" in out
    assert "Prakash" not in out and "[NAME]" in out
    assert residual == []


def test_hindi_and_kannada_schools_are_removed():
    hi, hi_left = _redact("मैं सरस्वती विद्या मंदिर स्कूल में पढ़ती हूँ।")
    kn, kn_left = _redact("ನಾನು ಸರ್ಕಾರಿ ಪ್ರೌಢ ಶಾಲೆಯಲ್ಲಿ ಓದುತ್ತೇನೆ.")
    assert "सरस्वती" not in hi and "[SCHOOL_OR_WORKPLACE]" in hi
    assert "ಸರ್ಕಾರಿ" not in kn and "[SCHOOL_OR_WORKPLACE]" in kn
    assert hi_left == kn_left == []


def test_hindi_and_kannada_relations_and_ages_are_generalised():
    hi, hi_left = _redact("मेरे चाचा ने मेरा पीछा किया। मेरी उम्र 15 वर्ष है।")
    kn, kn_left = _redact("ಅವಳ ಚಿಕ್ಕಪ್ಪ ಹಿಂಬಾಲಿಸಿದನು. ನನಗೆ 15 ವರ್ಷ.")
    assert "एक रिश्तेदार" in hi and "चाचा" not in hi and "15" not in hi
    assert "ಒಬ್ಬ ಸಂಬಂಧಿ" in kn and "ಚಿಕ್ಕಪ್ಪ" not in kn and "15" not in kn
    assert hi_left == kn_left == []


# ---------- access ----------

def test_another_officer_cannot_preview(story):
    _preview_status = story.post(f"/police/cases/{story.ids['a']}/copies/preview", {"profile": "public"},
                                 story.staff("meena.iyer"), expect=404)
    assert _preview_status.json() == {"detail": "Not found"}


def test_another_officer_cannot_open_a_copy(story):
    created = story.post(f"/police/cases/{story.ids['a']}/copies", {"profile": "public"}, story.staff("kavitha.rao"), expect=201).json()
    story.get(f"/police/copies/{created['id']}", story.staff("meena.iyer"), expect=404)


def test_only_the_stations_supervisor_can_review(story):
    copy_id = _insert_copy(story.ids["a"], "needs_review", 4, "kavitha.rao")
    story.post(f"/police/copies/{copy_id}/decide", {"approve": True}, story.staff("vikram.singh"), expect=404)
    story.post(f"/police/copies/{copy_id}/decide", {"approve": True}, story.staff("kavitha.rao"), expect=403)


# ---------- review path ----------

def test_medium_risk_copy_goes_to_the_supervisor_and_is_released_on_approval(story):
    copy_id = _insert_copy(story.ids["a"], "needs_review", 4, "kavitha.rao")
    prakash = story.staff("prakash.reddy")
    queue = story.get("/police/copies", prakash, expect=200).json()
    assert queue[0]["id"] == copy_id and queue[0]["status"] == "needs_review"
    d = story.post(f"/police/copies/{copy_id}/decide", {"approve": True}, prakash, expect=200).json()
    assert (d["status"], d["approved_by"]) == ("released", "SHO Prakash Reddy")


def test_a_copy_cannot_be_decided_twice(story):
    copy_id = _insert_copy(story.ids["a"], "needs_review", 4, "kavitha.rao")
    prakash = story.staff("prakash.reddy")
    story.post(f"/police/copies/{copy_id}/decide", {"approve": False}, prakash, expect=200)
    r = story.post(f"/police/copies/{copy_id}/decide", {"approve": True}, prakash, expect=409)
    assert r.json()["detail"] == "This copy is not waiting for review."


# ---------- incomplete form ----------

# The father is named only in her account, in a phrasing the rules do not know, and her form leaves him out.
FATHER = "ಮಂಜುನಾಥ ಗೌಡ"
INCOMPLETE = {
    "identity": {"name": "ಕಾವ್ಯ ಗೌಡ", "phone": "9845098450", "address": "14, 2ನೇ ಅಡ್ಡರಸ್ತೆ, ಹೊಸಹಳ್ಳಿ", "pincode": "560041",
                 "mother_name": "ಸುನೀತಾ ಗೌಡ", "school_or_workplace": "ಸರ್ಕಾರಿ ಪ್ರೌಢ ಶಾಲೆ", "age": 20},
    "incident": {"date": "2026-11-02", "locality": "ಹೊಸಹಳ್ಳಿ", "pincode": "560041"},
    "narrative": f"ಒಬ್ಬ ವ್ಯಕ್ತಿ ನನ್ನನ್ನು ಹಿಂಬಾಲಿಸಿದನು. ನನ್ನ ತಂದೆ {FATHER.split()[0]} ಅವರು ಪೊಲೀಸರಿಗೆ ಕರೆ ಮಾಡಿದರು.",
    "language": "kn",
}


def _file_and_copy(kv, complaint, profile="public"):
    case_id = kv.post("/survivor/complaints", complaint, kv.survivor(), expect=201).json()["id"]
    officer = sql("SELECT u.username FROM cases c JOIN users u ON u.id = c.assigned_officer_id WHERE c.id = ?", (case_id,))[0]["username"]
    token = kv.staff(officer)
    kv.post(f"/police/cases/{case_id}/accept", {}, token, expect=200)
    return token, kv.post(f"/police/cases/{case_id}/copies", {"profile": profile}, token, expect=201).json()


def test_a_missed_name_scores_zero_but_waits_for_a_supervisor(story):
    token, created = _file_and_copy(story, INCOMPLETE)
    assert (created["risk_score"], created["status"], created["missing"]) == (0, "needs_review", ["Father's name"])
    # This is the failure the rule exists for: the re-check found nothing, yet the name is still there to be read.
    prakash = story.staff("prakash.reddy")
    body = story.get(f"/police/copies/{created['id']}", prakash, expect=200).json()
    assert FATHER.split()[0] in json.dumps(body["sections"], ensure_ascii=False)
    story.post(f"/police/copies/{created['id']}/decide", {"approve": True}, token, expect=403)
    assert story.post(f"/police/copies/{created['id']}/decide", {"approve": False}, prakash, expect=200).json()["status"] == "blocked"


def test_the_same_complaint_with_a_complete_form_is_released_clean(story):
    full = {**INCOMPLETE, "identity": {**INCOMPLETE["identity"], "father_name": FATHER}}
    token, created = _file_and_copy(story, full)
    assert (created["risk_score"], created["status"], created["missing"]) == (0, "released", [])
    assert FATHER.split()[0] not in story.get(f"/police/copies/{created['id']}", token, expect=200).text


def test_a_blank_or_too_short_detail_counts_as_missing():
    full = {"father_name": "Ravi", "mother_name": "Asha", "school_or_workplace": "ABC School"}
    assert _missing(full, "public") == []
    assert _missing({**full, "father_name": "  "}, "public") == ["Father's name"]
    assert _missing({**full, "mother_name": "-"}, "public") == ["Mother's name"]


def test_a_court_copy_needs_the_parents_names_but_not_the_school(story):
    assert _missing({"father_name": "Ravi", "mother_name": "Asha"}, "court") == []
    p = _preview(story, story.staff("meena.iyer"), story.ids["b"], "court").json()["kavach"]
    assert (p["decision"], p["missing"]) == ("needs_review", ["Father's name"])


def test_an_incomplete_form_never_softens_a_block():
    six = [{"points": 6}]
    assert _gate(9, "public", six, ["Father's name"]) == "blocked"
    assert _gate(6, "court", six, ["Father's name"]) == "blocked"
    assert _gate(4, "public", [{"points": 3}], []) == "needs_review"


# ---------- blocked copy ----------

def test_a_blocked_copy_returns_findings_never_text(story):
    copy_id = _insert_copy(story.ids["a"], "blocked", 9, "kavitha.rao")
    r = story.get(f"/police/copies/{copy_id}", story.staff("kavitha.rao"), expect=200)
    body = r.json()
    assert body["status"] == "blocked" and body["findings"]
    assert "header" not in body and "sections" not in body and "SECRET TEXT" not in r.text
