"""Change tracking for complaints read from a page: the reader's version is worked out again on the server from the
text read from her page, her corrections are sealed (encrypted) in the vault, and the case, the audit log and the
officer get only the labels of the fields she changed, never the values."""
from app import crypto, vault
from app.db import get_db
from tests.helpers import sql
from tests.test_scan_reading import EN, PDF_URL

# What the reader fills in from EN (see test_scan_reading), as the form sends it unchanged.
AS_READ = {
    "identity": {"name": "Ananya Gowda", "age": 15, "phone": "9000000001", "father_name": "Ramesh Gowda", "mother_name": "Sunitha Gowda",
                 "school_or_workplace": "Government High School, Jayanagar", "address": "No. 14, 2nd Main Road, Jayanagar, Bengaluru",
                 "pincode": "560041"},
    "incident": {"date": "2026-03-05", "locality": "Hebbal", "pincode": "560041", "place": "bus stop"},
    "narrative": None,  # filled below from the reader
    "source": "scan", "scan_image": PDF_URL, "ocr_text": EN,
}


def as_read():
    from app.extract import extract
    body = {k: (dict(v) if isinstance(v, dict) else v) for k, v in AS_READ.items()}
    r = extract(EN)
    body["narrative"], body["accused"] = r["narrative"], r["accused"]
    return body


def sealed_changes(case_id):
    with get_db() as db, db.acting_as("system"):
        found = vault.get_file(db, case_id, "ocr_corrections")
    return found


def test_sent_as_read_records_no_changes(kv):
    s = kv.survivor()
    body = as_read()
    assert kv.post("/survivor/changes", {**body, "scan_image": None}, s, expect=200).json() == {"changed": []}
    case = kv.post("/survivor/complaints", body, s, expect=201).json()["id"]
    assert sealed_changes(case) is None
    assert sql("SELECT detail FROM audit_log WHERE action = 'survivor_corrections' AND case_id = ?", (case,))[0]["detail"] == "changed=0 fields=-"
    officer = kv.staff("kavitha.rao")
    kv.post(f"/police/cases/{case}/accept", {}, officer, expect=200)
    assert kv.get(f"/police/cases/{case}", officer).json()["corrected_by_survivor"] == []


def test_one_corrected_field_is_recorded_encrypted_and_shown_as_a_label(kv):
    s = kv.survivor()
    body = as_read()
    body["identity"]["address"] = "No. 41, 2nd Main Road, Jayanagar, Bengaluru"  # the reader got the house number wrong
    assert kv.post("/survivor/changes", {**body, "scan_image": None}, s).json() == {"changed": [{"field": "address", "label": "Address"}]}
    case = kv.post("/survivor/complaints", body, s, expect=201).json()["id"]

    # Both values, sealed in the vault (and only readable with the vault key)
    mime, data = sealed_changes(case)
    import json
    assert mime == "application/json" and json.loads(data)["changes"] == [
        {"field": "address", "label": "Address", "read": "No. 14, 2nd Main Road, Jayanagar, Bengaluru", "sent": "No. 41, 2nd Main Road, Jayanagar, Bengaluru"}]
    raw = sql("SELECT ciphertext, key_id FROM vault_files WHERE case_id = ? AND kind = 'ocr_corrections'", (case,))[0]
    assert b"No. 41" not in bytes(raw["ciphertext"]) and b"No. 14" not in bytes(raw["ciphertext"]) and raw["key_id"] == crypto.KEY_ID

    # Labels and a count only, in the audit log and on the case
    audit = sql("SELECT detail FROM audit_log WHERE action = 'survivor_corrections' AND case_id = ?", (case,))[0]["detail"]
    assert audit == "changed=1 fields=address"
    everything_logged = " ".join(r["detail"] or "" for r in sql("SELECT detail FROM audit_log"))
    assert "No. 41" not in everything_logged and "No. 14" not in everything_logged
    assert "No. 41" not in sql("SELECT case_sheet_json FROM cases WHERE id = ?", (case,))[0]["case_sheet_json"]
    officer = kv.staff("kavitha.rao")
    kv.post(f"/police/cases/{case}/accept", {}, officer, expect=200)
    sheet = kv.get(f"/police/cases/{case}", officer).json()
    assert sheet["corrected_by_survivor"] == ["Address"] and "No. 41" not in str(sheet)


def test_the_machine_version_comes_from_the_page_text_not_from_the_browser(kv):
    """She fills a field the reader left empty and changes the account: both count, worked out from the page text."""
    s = kv.survivor()
    body = as_read()
    body["identity"]["guardian_name"] = "Lakshmi Gowda"
    body["narrative"] += " I can identify him."
    changed = kv.post("/survivor/changes", {**body, "scan_image": None}, s).json()["changed"]
    assert [c["field"] for c in changed] == ["guardian_name", "narrative"]


def test_typed_complaints_have_no_change_record(kv):
    from app.demo import CHILD
    case = kv.post("/survivor/complaints", CHILD, kv.survivor(), expect=201).json()["id"]
    assert sealed_changes(case) is None
    assert sql("SELECT COUNT(*) AS n FROM audit_log WHERE action = 'survivor_corrections' AND case_id = ?", (case,))[0]["n"] == 0
    officer = kv.staff("kavitha.rao")
    kv.post(f"/police/cases/{case}/accept", {}, officer, expect=200)
    assert kv.get(f"/police/cases/{case}", officer).json()["corrected_by_survivor"] is None
