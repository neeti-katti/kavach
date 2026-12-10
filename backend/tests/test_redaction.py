"""Redaction suite (16 checks, from the Phase 5 report): name-only redaction vs the six-layer engine, the risk-based
release gate, access to copies, the supervisor review path and blocked copies. (The printed-PDF check needs a real
browser and lives in frontend/e2e.)"""
import json

import pytest

from app.redaction import apply, build_context, detect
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
@pytest.mark.parametrize("case, officer, naive_score", [("a", "kavitha.rao", 45), ("b", "meena.iyer", 21), ("c", "neha.verma", 27)],
                         ids=["child-bengaluru", "adult-bengaluru", "hindi-delhi"])
def test_name_only_is_blocked_and_kavach_is_released(story, case, officer, naive_score):
    p = _preview(story, story.staff(officer), story.ids[case]).json()
    assert (p["naive"]["score"], p["naive"]["decision"]) == (naive_score, "blocked")
    assert (p["kavach"]["score"], p["kavach"]["decision"]) == (0, "released")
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


# ---------- blocked copy ----------

def test_a_blocked_copy_returns_findings_never_text(story):
    copy_id = _insert_copy(story.ids["a"], "blocked", 9, "kavitha.rao")
    r = story.get(f"/police/copies/{copy_id}", story.staff("kavitha.rao"), expect=200)
    body = r.json()
    assert body["status"] == "blocked" and body["findings"]
    assert "header" not in body and "sections" not in body and "SECRET TEXT" not in r.text
