"""The accept deadline. Every assigned case must be accepted within ACCEPT_WINDOW_SECONDS.

sweep() finds cases past their deadline, all from the database (so it survives restarts and works with several
servers: rows are locked with SKIP LOCKED, and a case escalates only once):
  - the case is marked escalated, so it shows in the station supervisor's "Not accepted in time" queue
  - the officer's miss is recorded; she can still accept late until the case is reassigned, but is never offered
    the same case again
  - the Cyber Cell gets a "Case not accepted" alert (high for a child or urgent case). Case number and officer only,
    never survivor details
With AUTO_REASSIGN_AFTER_SECONDS set (default 0 = off), a case still not accepted that long after its deadline moves
to the next eligible officer at the same station. Never to another station.

It runs in a background thread every SWEEP_INTERVAL_SECONDS and also whenever police screens load.
"""
import logging
import threading
from datetime import datetime, timedelta, timezone

from . import audit
from . import evidence
from .allocation import choose_officer, transfer
from .config import ACCEPT_WINDOW_SECONDS, AUTO_REASSIGN_AFTER_SECONDS, SWEEP_INTERVAL_SECONDS
from .db import DB, get_db, now_iso
from .security import raise_alert

log = logging.getLogger("kavach.sweeper")


def _window_text(seconds: int) -> str:
    if seconds % 3600 == 0:
        return f"{seconds // 3600} hour{'s' if seconds != 3600 else ''}"
    if seconds % 60 == 0:
        return f"{seconds // 60} minute{'s' if seconds != 60 else ''}"
    return f"{seconds} seconds"


def timed_out_officers(db: DB, case_id: str) -> set[int]:
    return {r["officer_id"] for r in db.execute("SELECT officer_id FROM accept_timeouts WHERE case_id = ?", (case_id,))}


def sweep(db: DB) -> dict:
    """One pass. Call as the system (db.acting_as("system") or get_db()). Returns what it did."""
    now = now_iso()
    escalated, moved = [], []
    rows = db.execute(
        "SELECT c.id, c.assigned_officer_id, c.assigned_at, c.accept_by, c.is_child, c.urgent, u.display_name, u.badge "
        "FROM cases c JOIN users u ON u.id = c.assigned_officer_id "
        "WHERE c.status IN ('assigned','statement_scheduled','investigating') AND c.sealed = 0 AND c.accepted_at IS NULL "
        "AND c.escalated = 0 AND c.accept_by IS NOT NULL "
        "AND c.accept_by < ? AND c.is_canary = 0 ORDER BY c.accept_by FOR UPDATE OF c SKIP LOCKED", (now,)).fetchall()
    for r in rows:
        db.execute("UPDATE cases SET escalated = 1, updated_at = ? WHERE id = ?", (now, r["id"]))
        db.execute("INSERT INTO accept_timeouts(case_id, officer_id, assigned_at, accept_by, timed_out_at) VALUES (?,?,?,?,?) "
                   "ON CONFLICT DO NOTHING", (r["id"], r["assigned_officer_id"], r["assigned_at"] or now, r["accept_by"], now))
        kind = ", ".join(k for k, on in (("child", r["is_child"]), ("urgent", r["urgent"])) if on)
        raise_alert(db, "not_accepted", "high" if (r["is_child"] or r["urgent"]) else "medium",
                    f"Case not accepted: {r['id']}{f' ({kind})' if kind else ''} was assigned to {r['display_name']} ({r['badge']}) "
                    f"and not accepted within {_window_text(ACCEPT_WINDOW_SECONDS)}. Escalated to the station supervisor.",
                    target=r["id"])
        audit.log(db, "allocation_escalated", case_id=r["id"], detail=f"officer={r['badge']} not accepted within the window")
        escalated.append(r["id"])

    if AUTO_REASSIGN_AFTER_SECONDS > 0:
        cutoff = (datetime.now(timezone.utc) - timedelta(seconds=AUTO_REASSIGN_AFTER_SECONDS)).isoformat(timespec="seconds")
        late = db.execute(
            "SELECT c.id, c.station_id, c.is_child, u.badge FROM cases c JOIN users u ON u.id = c.assigned_officer_id "
            "WHERE c.status IN ('assigned','statement_scheduled','investigating') AND c.accepted_at IS NULL AND c.escalated = 1 "
            "AND c.sealed = 0 AND c.accept_by < ? "
            "AND c.is_canary = 0 ORDER BY c.accept_by FOR UPDATE OF c SKIP LOCKED", (cutoff,)).fetchall()
        for r in late:
            officer, reason = choose_officer(db, r["station_id"], bool(r["is_child"]), exclude=timed_out_officers(db, r["id"]))
            if not officer:
                continue  # nobody else eligible at this station: it stays in the supervisor's queue
            transfer(db, r["id"], officer, f"Reassigned automatically: {r['badge']} did not accept in time. {reason}", None, "system")
            audit.log(db, "auto_reassigned", case_id=r["id"], detail=f"from={r['badge']} to={officer['badge']}")
            moved.append(r["id"])
    return {"escalated": escalated, "reassigned": moved}


class Sweeper:
    """Background thread: one sweep every SWEEP_INTERVAL_SECONDS (0 = off; the request-path sweeps still run)."""

    def __init__(self, interval: int = SWEEP_INTERVAL_SECONDS):
        self.interval = interval
        self.stop_event = threading.Event()
        self.thread: threading.Thread | None = None

    def start(self) -> None:
        if self.interval > 0:
            self.thread = threading.Thread(target=self._run, name="kavach-sweeper", daemon=True)
            self.thread.start()

    def _run(self) -> None:
        while not self.stop_event.wait(self.interval):
            try:
                with get_db() as db:
                    sweep(db)
                with get_db() as db:
                    evidence.purge(db)  # camera evidence past retention
            except Exception:  # keep running; the next pass tries again
                log.exception("accept-deadline sweep failed")

    def stop(self) -> None:
        self.stop_event.set()
        if self.thread:
            self.thread.join(timeout=5)
