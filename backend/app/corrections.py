"""Change tracking for complaints read from a page: what the reader filled in, against what she sent.

The machine version is worked out again here from the text read from her page (the same rules as the form used), so
it does not depend on anything the browser claims. The field-by-field differences, with both values, are sealed in the
vault (kind "ocr_corrections", AES-256-GCM). The case and the audit log get only the names of the changed fields and
how many, never the values: officers see "corrected by survivor" next to those labels.
"""
import json

from .extract import extract

# Report fields she can correct on the review screen, with the label officers and the survivor see.
LABELS = {
    "name": "Name", "age": "Age", "father_name": "Father's name", "mother_name": "Mother's name",
    "guardian_name": "Guardian's name", "school_or_workplace": "School or workplace", "address": "Address",
    "pincode": "Home pin code", "email": "Email",
    "incident.date": "Incident date", "incident.time": "Incident time", "incident.locality": "Locality",
    "incident.pincode": "Incident pin code", "incident.place": "Where it happened",
    "accused": "Person responsible", "narrative": "Her account",
}


def _norm(value) -> str:
    return " ".join(str(value).split()) if value not in (None, "") else ""


def machine_fields(ocr_text: str) -> dict[str, str]:
    r = extract(ocr_text)
    out = {k: r["identity"].get(k) for k in LABELS if "." not in k and k not in ("accused", "narrative")}
    out.update({f"incident.{k}": r["incident"].get(k) for k in ("date", "time", "locality", "pincode", "place")})
    out["accused"] = r["accused"]
    out["narrative"] = r["narrative"]
    return {k: _norm(v) for k, v in out.items()}


def final_fields(body) -> dict[str, str]:
    i = body.identity.model_dump()
    out = {k: i.get(k) for k in LABELS if "." not in k and k not in ("accused", "narrative")}
    out.update({f"incident.{k}": getattr(body.incident, k) for k in ("date", "time", "locality", "pincode", "place")})
    out["accused"] = body.accused
    out["narrative"] = body.narrative
    return {k: _norm(v) for k, v in out.items()}


def diff(ocr_text: str, body) -> list[dict]:
    """[{field, label, read, sent}] for every field she changed, added or cleared. Her phone is never compared: it
    comes from her sign-in, not from the page."""
    before, after = machine_fields(ocr_text), final_fields(body)
    return [{"field": k, "label": LABELS[k], "read": before[k] or None, "sent": after[k] or None}
            for k in LABELS if before.get(k, "") != after.get(k, "")]


def sealed(changes: list[dict]) -> bytes:
    return json.dumps({"version": 1, "changes": changes}, ensure_ascii=False).encode()
