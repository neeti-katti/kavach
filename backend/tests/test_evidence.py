"""Camera evidence: a detection opens one evidence slot, the officer's browser fills it once with a JPEG still and a
WebM clip, the server stores both encrypted with their own key, only the Cyber Cell can see them (everyone else gets
"not found"), every view is logged, and retention deletes them unless held."""
import base64

import pytest
from cryptography.exceptions import InvalidTag

from app import crypto, evidence
from tests.helpers import sql
from app.db import get_db


def run_purge() -> dict:
    with get_db() as db:
        return evidence.purge(db)

JPEG = b"\xff\xd8\xff\xe0" + b"\x00\x10JFIF\x00" + bytes(range(256)) * 4 + b"\xff\xd9"


def _el(eid: bytes, payload: bytes) -> bytes:
    return eid + b"\x01" + len(payload).to_bytes(7, "big") + payload


def webm(seconds: float = 6.0, fps: int = 5) -> bytes:
    """A small WebM in the layout MediaRecorder writes: unknown-size Segment and Clusters, SimpleBlocks."""
    unknown = b"\x01" + b"\xff" * 7
    out = _el(b"\x1a\x45\xdf\xa3", _el(b"\x42\x82", b"webm")) + b"\x18\x53\x80\x67" + unknown
    frames = int(seconds * fps) + 1
    for start in range(0, frames, 10):  # a cluster every 10 frames
        tc = start * 1000 // fps
        out += b"\x1f\x43\xb6\x75" + unknown + _el(b"\xe7", tc.to_bytes(4, "big"))
        for f in range(start, min(start + 10, frames)):
            rel = f * 1000 // fps - tc
            out += _el(b"\xa3", b"\x81" + rel.to_bytes(2, "big", signed=True) + b"\x80" + b"frame-data" * 20)
    return out


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


def detect(kv, token, device="phone", score=0.91):
    return kv.post("/police/camera/event", {"kind": "phone", "device": device, "page": "/police/cases", "score": score, "evidence": True}, token).json()


def send(kv, token, evidence_id, still=JPEG, clip=None, expect=200):
    return kv.post(f"/police/camera/evidence/{evidence_id}", {"still": b64(still), "clip": b64(clip if clip is not None else webm())},
                   token, expect=expect)


def camera_alert(kv):
    return next(a for a in kv.get("/security/alerts", kv.staff("anita.desai")).json() if a["kind"] == "camera")


def test_a_detection_produces_an_alert_with_viewable_evidence(story):
    kavitha = story.staff("kavitha.rao")
    out = detect(story, kavitha, device="tablet")
    assert out["alert"] is True and out["evidence_id"]
    assert send(story, kavitha, out["evidence_id"]).json() == {"ok": True, "clip_ms": 6000}
    alert = camera_alert(story)
    assert alert["detail"].startswith("Tablet seen pointing at the screen of Insp. Kavitha Rao (KA-4412)")
    assert alert["actor"]["badge"] == "KA-4412" and alert["target"] == "/police/cases"
    ev = alert["evidence"]
    assert ev["status"] == "stored" and ev["device"] == "tablet" and ev["confidence"] == pytest.approx(0.91)
    assert ev["clip_ms"] == 6000 and ev["held"] is False and ev["delete_at"]
    anita = story.staff("anita.desai")
    r = story.get(f"/security/evidence/{ev['id']}/still", anita)
    assert r.content == JPEG and r.headers["content-type"] == "image/jpeg"
    r = story.get(f"/security/evidence/{ev['id']}/clip", anita)
    assert r.content == webm() and r.headers["content-type"] == "video/webm"
    views = sql("SELECT detail FROM audit_log WHERE action = 'evidence_viewed' ORDER BY id")
    assert [v["detail"] for v in views] == [f"evidence={ev['id']} part=still", f"evidence={ev['id']} part=clip"]


def test_evidence_is_encrypted_at_rest_with_its_own_key(story):
    kavitha = story.staff("kavitha.rao")
    eid = detect(story, kavitha)["evidence_id"]
    send(story, kavitha, eid)
    row = sql("SELECT * FROM camera_evidence WHERE id = ?", (eid,))[0]
    assert b"JFIF" not in bytes(row["still_enc"]) and b"webm" not in bytes(row["clip_enc"])
    assert crypto.decrypt_evidence(row["still_nonce"], row["still_enc"], f"evidence:{eid}:still") == JPEG
    with pytest.raises(InvalidTag):  # the identity vault's key cannot open it
        crypto.decrypt(row["still_nonce"], row["still_enc"], f"evidence:{eid}:still")
    with pytest.raises(InvalidTag):  # and it cannot be moved onto another row
        crypto.decrypt_evidence(row["still_nonce"], row["still_enc"], f"evidence:{eid + 1}:still")
    assert crypto.load_key("evidence.key") != crypto.load_key("vault.key")


def test_only_the_cyber_cell_can_see_evidence(story):
    kavitha = story.staff("kavitha.rao")
    eid = detect(story, kavitha)["evidence_id"]
    send(story, kavitha, eid)
    for token in (kavitha, story.staff("prakash.reddy"), story.staff("meena.iyer"), story.survivor()):
        for part in ("still", "clip"):
            story.get(f"/security/evidence/{eid}/{part}", token, expect=404)
        story.post(f"/security/evidence/{eid}/hold", {"held": True}, token, expect=404)
    story.get(f"/security/evidence/{eid}/still", None, expect=401)
    assert sql("SELECT COUNT(*) AS n FROM audit_log WHERE action = 'evidence_viewed'") == [{"n": 0}]


def test_one_upload_per_detection_and_only_by_that_officer(story):
    kavitha = story.staff("kavitha.rao")
    eid = detect(story, kavitha)["evidence_id"]
    send(story, story.staff("meena.iyer"), eid, expect=404)
    send(story, kavitha, eid)
    assert send(story, kavitha, eid, expect=409).json()["detail"] == "Evidence for this detection was already sent."
    again = detect(story, kavitha)  # same minute: no new alert, no new evidence
    assert again == {"ok": True, "alert": False}
    assert sql("SELECT COUNT(*) AS n FROM camera_evidence") == [{"n": 1}]


def test_no_evidence_without_a_detection(story):
    kavitha = story.staff("kavitha.rao")
    assert "evidence_id" not in story.post("/police/camera/event", {"kind": "lost", "page": "/police", "evidence": True}, kavitha).json()
    send(story, kavitha, 999, expect=404)
    assert sql("SELECT COUNT(*) AS n FROM camera_evidence") == [{"n": 0}]


def test_the_server_checks_type_length_and_size(story):
    kavitha = story.staff("kavitha.rao")
    eid = detect(story, kavitha)["evidence_id"]
    assert send(story, kavitha, eid, still=b"\x89PNG\r\n" + JPEG, expect=400).json()["detail"] == "The photo must be a JPEG."
    assert send(story, kavitha, eid, clip=b"RIFF....AVI " + bytes(100), expect=400).json()["detail"] == "The clip must be a WebM video."
    assert send(story, kavitha, eid, clip=webm(seconds=25), expect=400).json()["detail"] == "The clip is too long."
    send(story, kavitha, eid, clip=b"\x1a\x45\xdf\xa3" + bytes(evidence.MAX_CLIP_BYTES), expect=413)
    story.post(f"/police/camera/evidence/{eid}", {"still": "not base64!", "clip": b64(webm())}, kavitha, expect=400)
    send(story, kavitha, eid)  # the slot is still open after refused attempts


def test_too_late_uploads_are_refused_and_empty_slots_marked_missing(story):
    kavitha = story.staff("kavitha.rao")
    eid = detect(story, kavitha)["evidence_id"]
    sql("UPDATE camera_evidence SET created_at = '2026-01-01T00:00:00+00:00' WHERE id = ?", (eid,))
    assert send(story, kavitha, eid, expect=409).json()["detail"] == "Too late to send evidence for this detection."
    sql("UPDATE camera_evidence SET created_at = to_char(now() - interval '10 minutes', 'YYYY-MM-DD\"T\"HH24:MI:SS+00:00') WHERE id = ?", (eid,))
    assert run_purge()["missing"] == [eid]
    assert camera_alert(story)["evidence"]["status"] == "missing"


def test_retention_deletes_evidence_unless_held(story):
    anita = story.staff("anita.desai")
    ids = []
    for name in ("kavitha.rao", "meena.iyer"):
        token = story.staff(name)
        eid = detect(story, token)["evidence_id"]
        send(story, token, eid)
        ids.append(eid)
    held = story.post(f"/security/evidence/{ids[1]}/hold", {"held": True}, anita).json()
    assert held["held"] is True and held["delete_at"] is None
    sql("UPDATE camera_evidence SET created_at = '2026-01-01T00:00:00+00:00'")  # older than 30 days
    assert run_purge()["deleted"] == [ids[0]]
    row = sql("SELECT status, still_enc, clip_enc, deleted_at FROM camera_evidence WHERE id = ?", (ids[0],))[0]
    assert row["status"] == "deleted" and row["still_enc"] is None and row["clip_enc"] is None and row["deleted_at"]
    story.get(f"/security/evidence/{ids[0]}/still", anita, expect=404)
    story.get(f"/security/evidence/{ids[1]}/clip", anita)  # held: still there
    assert sql("SELECT detail FROM audit_log WHERE action = 'evidence_deleted'")[0]["detail"] == f"retention=30.0d ids=[{ids[0]}]"
    story.post(f"/security/evidence/{ids[1]}/hold", {"held": False}, anita)
    assert run_purge()["deleted"] == [ids[1]]
    assert [a["detail"] for a in sql("SELECT action AS detail FROM audit_log WHERE action LIKE 'evidence_%' AND action IN ('evidence_held','evidence_released') ORDER BY id")] == ["evidence_held", "evidence_released"]


def test_webm_reader_on_the_structure_mediarecorder_writes():
    info = evidence.webm_info(webm(seconds=3, fps=10))
    assert info == {"doctype": "webm", "blocks": 31, "ms": 3000}
    with pytest.raises(ValueError):
        evidence.webm_info(b"not a webm file")


def test_the_background_sweeper_deletes_expired_evidence(story):
    import time
    from app import sweeper
    kavitha = story.staff("kavitha.rao")
    eid = detect(story, kavitha)["evidence_id"]
    send(story, kavitha, eid)
    sql("UPDATE camera_evidence SET created_at = '2026-01-01T00:00:00+00:00'")
    s = sweeper.Sweeper(interval=1)
    s.start()
    try:
        deadline = time.time() + 10
        while time.time() < deadline and sql("SELECT status FROM camera_evidence")[0]["status"] != "deleted":
            time.sleep(0.2)
    finally:
        s.stop()
    assert sql("SELECT status FROM camera_evidence") == [{"status": "deleted"}]
