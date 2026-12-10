"""Camera evidence: when the camera guard sees a device pointed at a police screen, the officer's browser sends a
still (the frame with the highest confidence) and a short clip (about 5 s before, up to 10 s after). Nothing is sent
when nothing is detected.

- One evidence slot per alert, created with the alert (so the one-alert-per-minute limit also limits evidence), filled
  by exactly one upload from the same officer within UPLOAD_WINDOW seconds.
- The server checks the files themselves: a JPEG still, a WebM clip whose blocks span at most MAX_CLIP_MS.
- Stored encrypted with KAVACH_EVIDENCE_KEY (separate from the identity vault), bound to the row through associated
  data. Linked to the alert and the officer, never to a survivor.
- Only the Cyber Cell can see it; every other role gets "not found". Every view is audit-logged.
- Deleted after EVIDENCE_RETENTION_DAYS unless the Cyber Cell holds it.
"""
import base64
import binascii
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field

from . import audit, crypto
from .auth import current_user, require_roles
from .config import EVIDENCE_RETENTION_DAYS
from .db import DB, db_dep, now_iso

UPLOAD_WINDOW = 180            # seconds after the alert in which the browser may send its files
MISSING_AFTER = 300            # an empty slot older than this is marked "missing"
MAX_STILL_BYTES = 600_000
MAX_CLIP_BYTES = 3_000_000
MAX_CLIP_MS = 20_000
DEVICES = ("phone", "tablet", "camera", "binoculars")


# ---------- WebM check ----------

_MASTERS = {0x1A45DFA3, 0x18538067, 0x1F43B675, 0xA0}   # EBML header, Segment, Cluster, BlockGroup: read inside them


def _vint(buf: bytes, i: int, keep_marker: bool) -> tuple[int, int, bool]:
    first = buf[i]
    length = 1
    mask = 0x80
    while length <= 8 and not first & mask:
        mask >>= 1
        length += 1
    if length > 8 or i + length > len(buf):
        raise ValueError("bad length")
    value = first if keep_marker else first & (mask - 1)
    for b in buf[i + 1:i + length]:
        value = (value << 8) | b
    unknown = not keep_marker and value == (1 << (7 * length)) - 1
    return value, i + length, unknown


def webm_info(buf: bytes) -> dict:
    """Doc type, number of video blocks and the time they span (ms), read from the EBML structure itself."""
    if buf[:4] != b"\x1a\x45\xdf\xa3":
        raise ValueError("not WebM")
    i, doctype, cluster_tc, times = 0, None, 0, []
    while i < len(buf):
        eid, i, _ = _vint(buf, i, True)
        size, i, unknown = _vint(buf, i, False)
        if eid in _MASTERS:
            continue                                  # descend: its children follow
        if unknown or i + size > len(buf):
            if i + size > len(buf) and eid in (0xA3, 0xA1):
                break                                 # a block cut short at the end; keep what came before
            raise ValueError("bad element")
        body = buf[i:i + size]
        if eid == 0x4282:
            doctype = body.decode("ascii", "replace")
        elif eid == 0xE7:
            cluster_tc = int.from_bytes(body, "big")
        elif eid in (0xA3, 0xA1) and size >= 4:
            _, j, _ = _vint(body, 0, False)
            times.append(cluster_tc + int.from_bytes(body[j:j + 2], "big", signed=True))
        i += size
    return {"doctype": doctype, "blocks": len(times), "ms": (max(times) - min(times)) if times else 0}


def _b64(value: str, limit: int, what: str) -> bytes:
    if len(value) > limit * 4 // 3 + 8:
        raise HTTPException(413, f"The {what} is too large.")
    try:
        return base64.b64decode(value, validate=True)
    except binascii.Error as e:
        raise HTTPException(400, f"The {what} is not valid.") from e


# ---------- officer's browser: one upload per detection ----------

police_router = APIRouter(prefix="/api/police/camera", tags=["camera"])


class EvidenceIn(BaseModel):
    still: str = Field(max_length=MAX_STILL_BYTES * 4 // 3 + 8)
    clip: str = Field(max_length=MAX_CLIP_BYTES * 4 // 3 + 8)


@police_router.post("/evidence/{evidence_id}")
def upload(evidence_id: int, body: EvidenceIn, user: dict = Depends(require_roles("officer", "supervisor")),
           db: DB = Depends(db_dep, scope="function")):
    still = _b64(body.still, MAX_STILL_BYTES, "photo")
    clip = _b64(body.clip, MAX_CLIP_BYTES, "clip")
    if len(still) > MAX_STILL_BYTES or len(clip) > MAX_CLIP_BYTES:
        raise HTTPException(413, "The evidence is too large.")
    if not still.startswith(b"\xff\xd8\xff"):
        raise HTTPException(400, "The photo must be a JPEG.")
    try:
        info = webm_info(clip)
    except (ValueError, IndexError) as e:
        raise HTTPException(400, "The clip must be a WebM video.") from e
    if info["doctype"] != "webm" or info["blocks"] < 1:
        raise HTTPException(400, "The clip must be a WebM video.")
    if info["ms"] > MAX_CLIP_MS:
        raise HTTPException(400, "The clip is too long.")
    with db.acting_as("system"):
        row = db.execute("SELECT * FROM camera_evidence WHERE id = ? FOR UPDATE", (evidence_id,)).fetchone()
        if not row or row["user_id"] != user["id"]:
            raise HTTPException(404, "Not found")
        if row["status"] != "awaiting":
            raise HTTPException(409, "Evidence for this detection was already sent.")
        if datetime.now(timezone.utc) - datetime.fromisoformat(row["created_at"]) > timedelta(seconds=UPLOAD_WINDOW):
            raise HTTPException(409, "Too late to send evidence for this detection.")
        sn, se = crypto.encrypt_evidence(still, f"evidence:{evidence_id}:still")
        cn, ce = crypto.encrypt_evidence(clip, f"evidence:{evidence_id}:clip")
        db.execute("UPDATE camera_evidence SET status = 'stored', received_at = ?, still_nonce = ?, still_enc = ?, clip_nonce = ?, "
                   "clip_enc = ?, still_bytes = ?, clip_bytes = ?, clip_ms = ? WHERE id = ?",
                   (now_iso(), sn, se, cn, ce, len(still), len(clip), info["ms"], evidence_id))
    audit.log(db, "evidence_received", actor=user, detail=f"evidence={evidence_id} still={len(still)}B clip={len(clip)}B {info['ms']}ms")
    return {"ok": True, "clip_ms": info["ms"]}


def open_slot(db: DB, alert_id: int, user: dict, device: str, confidence: float | None, page: str | None) -> int:
    with db.acting_as("system"):
        return db.execute("INSERT INTO camera_evidence(alert_id, user_id, device, confidence, page, created_at) "
                          "VALUES (?,?,?,?,?,?) RETURNING id", (alert_id, user["id"], device, confidence, page, now_iso())).lastrowid


# ---------- Cyber Cell ----------

security_router = APIRouter(prefix="/api/security/evidence", tags=["security"])


def cell_only(user: dict = Depends(current_user)) -> dict:
    """Evidence does not exist for anyone but the Cyber Cell: other roles get "not found", not "forbidden"."""
    if user["role"] != "security":
        raise HTTPException(404, "Not found")
    return user


def delete_at(created_at: str) -> str:
    return (datetime.fromisoformat(created_at) + timedelta(days=EVIDENCE_RETENTION_DAYS)).isoformat(timespec="seconds")


def summary(r) -> dict:
    return {"id": r["id"], "status": r["status"], "device": r["device"], "confidence": r["confidence"], "page": r["page"],
            "created_at": r["created_at"], "clip_ms": r["clip_ms"], "held": bool(r["held"]),
            "delete_at": None if r["held"] or r["status"] == "deleted" else delete_at(r["created_at"])}


def for_alerts(db: DB, alert_ids: list[int]) -> dict[int, dict]:
    if not alert_ids:
        return {}
    rows = db.execute("SELECT * FROM camera_evidence WHERE alert_id IN (" + ",".join("?" * len(alert_ids)) + ")", tuple(alert_ids))
    return {r["alert_id"]: summary(r) for r in rows}


def _stored(db: DB, evidence_id: int):
    row = db.execute("SELECT * FROM camera_evidence WHERE id = ?", (evidence_id,)).fetchone()
    if not row or row["status"] != "stored":
        raise HTTPException(404, "Not found")
    return row


@security_router.get("/{evidence_id}/still")
def still(evidence_id: int, user: dict = Depends(cell_only), db: DB = Depends(db_dep, scope="function")):
    row = _stored(db, evidence_id)
    data = crypto.decrypt_evidence(row["still_nonce"], row["still_enc"], f"evidence:{evidence_id}:still")
    audit.log(db, "evidence_viewed", actor=user, detail=f"evidence={evidence_id} part=still")
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@security_router.get("/{evidence_id}/clip")
def clip(evidence_id: int, user: dict = Depends(cell_only), db: DB = Depends(db_dep, scope="function")):
    row = _stored(db, evidence_id)
    data = crypto.decrypt_evidence(row["clip_nonce"], row["clip_enc"], f"evidence:{evidence_id}:clip")
    audit.log(db, "evidence_viewed", actor=user, detail=f"evidence={evidence_id} part=clip")
    return Response(data, media_type="video/webm", headers={"Cache-Control": "no-store"})


class HoldIn(BaseModel):
    held: bool


@security_router.post("/{evidence_id}/hold")
def hold(evidence_id: int, body: HoldIn, user: dict = Depends(cell_only), db: DB = Depends(db_dep, scope="function")):
    row = _stored(db, evidence_id)
    db.execute("UPDATE camera_evidence SET held = ?, held_by = ?, held_at = ? WHERE id = ?",
               (int(body.held), user["id"] if body.held else None, now_iso() if body.held else None, evidence_id))
    audit.log(db, "evidence_held" if body.held else "evidence_released", actor=user, detail=f"evidence={evidence_id}")
    return summary(db.execute("SELECT * FROM camera_evidence WHERE id = ?", (row["id"],)).fetchone())


# ---------- retention ----------

def purge(db: DB) -> dict:
    """Run as the system (from the sweeper). Wipes evidence past retention unless held; marks slots never filled."""
    now = datetime.now(timezone.utc)
    cutoff = (now - timedelta(days=EVIDENCE_RETENTION_DAYS)).isoformat(timespec="seconds")
    stale = (now - timedelta(seconds=MISSING_AFTER)).isoformat(timespec="seconds")
    ts = now.isoformat(timespec="seconds")
    deleted = [r["id"] for r in db.execute(
        "UPDATE camera_evidence SET status = 'deleted', deleted_at = ?, still_nonce = NULL, still_enc = NULL, clip_nonce = NULL, "
        "clip_enc = NULL WHERE status IN ('stored','missing','awaiting') AND held = 0 AND created_at < ? RETURNING id", (ts, cutoff))]
    missing = [r["id"] for r in db.execute(
        "UPDATE camera_evidence SET status = 'missing' WHERE status = 'awaiting' AND created_at < ? RETURNING id", (stale,))]
    if deleted:
        audit.log(db, "evidence_deleted", detail=f"retention={EVIDENCE_RETENTION_DAYS}d ids={deleted[:50]}")
    return {"deleted": deleted, "missing": missing}
