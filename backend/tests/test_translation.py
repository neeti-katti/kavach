"""English translation of Hindi and Kannada complaints for officers through Bhashini. The network calls are replaced
here; nothing leaves the machine in tests. What matters most: only the de-identified text is ever sent."""
import json

import pytest

from app import translate
from app.demo import CHILD, HINDI
from tests.helpers import HINDI_IDENTITY, sql

KANNADA = {**CHILD, "narrative": "ನನ್ನ ಹೆಸರು ಕಾವ್ಯ ರಾವ್. ಶಾಲೆಯಿಂದ ಮನೆಗೆ ಬರುವಾಗ ಒಬ್ಬ ವ್ಯಕ್ತಿ ನನ್ನನ್ನು ಹಿಂಬಾಲಿಸಿದ. ನನ್ನ ಫೋನ್ 9876543210.",
           "language": "kn"}


@pytest.fixture
def bhashini(monkeypatch):
    """A stand-in Bhashini: the config call returns a service and endpoint; compute "translates" by prefixing EN:."""
    monkeypatch.setattr(translate, "TRANSLATION_PROVIDER", "bhashini")
    monkeypatch.setattr(translate, "BHASHINI_USER_ID", "test-user")
    monkeypatch.setattr(translate, "BHASHINI_API_KEY", "test-key-not-real")
    calls = []
    behaviour = {"drop_markers": False, "down": False}

    def fake_post(url, payload, headers):
        calls.append((url, payload, headers))
        if behaviour["down"]:
            raise TimeoutError
        if url == translate.CONFIG_URL:
            src = payload["pipelineTasks"][0]["config"]["language"]["sourceLanguage"]
            return {"pipelineResponseConfig": [{"taskType": "translation", "config": [
                {"serviceId": f"svc-{src}-en", "modelId": "m", "language": {"sourceLanguage": src, "targetLanguage": "en"}}]}],
                "pipelineInferenceAPIEndPoint": {"callbackUrl": "https://compute.example/pipeline",
                                                 "inferenceApiKey": {"name": "Authorization", "value": "inference-key"}}}
        out = []
        for item in payload["inputData"]["input"]:
            text = item["source"]
            if behaviour["drop_markers"]:
                text = text.replace("KVT1Q", "someone")
            out.append({"source": item["source"], "target": f"EN: {text}"})
        return {"pipelineResponse": [{"taskType": "translation", "output": out}]}

    monkeypatch.setattr(translate, "_post", fake_post)
    translate._configs.clear()
    return calls, behaviour


def officer_for(case_id):
    return sql("SELECT u.username FROM cases c JOIN users u ON u.id = c.assigned_officer_id WHERE c.id = ?", (case_id,))[0]["username"]


def filed_and_accepted(kv, complaint):
    case = kv.post("/survivor/complaints", complaint, kv.survivor(), expect=201).json()["id"]
    officer = kv.staff(officer_for(case))
    kv.post(f"/police/cases/{case}/accept", {}, officer, expect=200)
    return case, officer


def test_hindi_complaint_is_translated_without_her_identity_leaving_the_server(kv, bhashini):
    calls, _ = bhashini
    case, officer = filed_and_accepted(kv, HINDI)
    sheet = kv.get(f"/police/cases/{case}", officer).json()
    assert sheet["translation_available"] and sheet["translation"] is None

    tr = kv.post(f"/police/cases/{case}/translate", {}, officer, expect=200).json()
    assert tr["provider"] == translate.PROVIDER == "Bhashini" and tr["from"] == "hi" and tr["complete"] is True
    assert tr["narrative"].startswith("EN: ") and "[SURVIVOR_NAME]" in tr["narrative"] and "[PHONE]" in tr["narrative"]
    assert tr["place"].startswith("EN: ") and tr["accused"].startswith("EN: ")

    sent = json.dumps([c[1] for c in calls], ensure_ascii=False)
    for value in HINDI_IDENTITY:
        assert value not in sent, f"{value} was sent to the translator"
    assert "[SURVIVOR_NAME]" not in sent and "KVT1Q" in sent  # tokens travel as markers
    config_call, compute_call = calls
    assert config_call[2] == {"userID": "test-user", "ulcaApiKey": "test-key-not-real"}
    assert config_call[1]["pipelineRequestConfig"]["pipelineId"] == translate.BHASHINI_PIPELINE_ID
    assert compute_call[0] == "https://compute.example/pipeline" and compute_call[2] == {"Authorization": "inference-key"}
    assert compute_call[1]["pipelineTasks"][0]["config"]["serviceId"] == "svc-hi-en"

    # Kept on the case and shown on the sheet; asking again does not call Bhashini again
    assert kv.get(f"/police/cases/{case}", officer).json()["translation"]["narrative"] == tr["narrative"]
    kv.post(f"/police/cases/{case}/translate", {}, officer, expect=200)
    assert len(calls) == 2
    logged = sql("SELECT detail FROM audit_log WHERE action = 'case_translated' AND case_id = ?", (case,))
    assert len(logged) == 1 and logged[0]["detail"].startswith("provider=bhashini from=hi chars=") and "EN:" not in logged[0]["detail"]


def test_kannada_uses_its_own_pipeline_and_the_config_is_reused(kv, bhashini):
    calls, _ = bhashini
    case, officer = filed_and_accepted(kv, KANNADA)
    kv.post(f"/police/cases/{case}/translate", {}, officer, expect=200)
    case2, officer2 = filed_and_accepted(kv, KANNADA)
    kv.post(f"/police/cases/{case2}/translate", {}, officer2, expect=200)
    assert [c[0] for c in calls].count(translate.CONFIG_URL) == 1  # one config call for both
    assert calls[0][1]["pipelineTasks"][0]["config"]["language"] == {"sourceLanguage": "kn", "targetLanguage": "en"}
    assert "ಕಾವ್ಯ" not in json.dumps([c[1] for c in calls], ensure_ascii=False)


def test_a_lost_placeholder_is_flagged(kv, bhashini):
    _, behaviour = bhashini
    behaviour["drop_markers"] = True
    case, officer = filed_and_accepted(kv, HINDI)
    assert kv.post(f"/police/cases/{case}/translate", {}, officer, expect=200).json()["complete"] is False


def test_bhashini_down_is_reported_and_nothing_is_kept(kv, bhashini):
    _, behaviour = bhashini
    behaviour["down"] = True
    case, officer = filed_and_accepted(kv, HINDI)
    r = kv.post(f"/police/cases/{case}/translate", {}, officer, expect=502).json()
    assert "Bhashini" in r["detail"]
    assert kv.get(f"/police/cases/{case}", officer).json()["translation"] is None


def test_who_and_what_can_be_translated(kv, bhashini):
    case = kv.post("/survivor/complaints", HINDI, kv.survivor(), expect=201).json()["id"]
    officer = kv.staff(officer_for(case))
    kv.post(f"/police/cases/{case}/translate", {}, officer, expect=409)  # accept first
    english, eofficer = filed_and_accepted(kv, CHILD)
    kv.post(f"/police/cases/{english}/translate", {}, eofficer, expect=400)
    kv.post(f"/police/cases/{case}/translate", {}, kv.survivor(), expect=403)


def test_off_unless_configured(kv):
    case, officer = filed_and_accepted(kv, HINDI)
    sheet = kv.get(f"/police/cases/{case}", officer).json()
    assert sheet["translation_available"] is False
    kv.post(f"/police/cases/{case}/translate", {}, officer, expect=404)


def test_long_text_is_sent_in_pieces_and_put_back_in_order():
    text = "\n".join(["पहला पैराग्राफ़। " * 40, "", "दूसरा। [SURVIVOR_NAME] ने कहा।"])
    pieces = translate._pieces(translate._protect(text, {}))
    assert all(len(p) <= translate.CHUNK + 20 for p in pieces) and len(pieces) > 3
    assert pieces.count("") == 1  # the blank line between paragraphs is kept
