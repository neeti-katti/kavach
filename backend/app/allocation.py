"""Allocation engine: every complaint reaches one named officer, a woman officer by default, and cannot be quietly ignored.

Rule, in order:
  1. officers at the case's station who are on duty and not locked
  2. women officers first (all officers only if no woman is on duty)
  3. for a child survivor, officers trained for child cases first
  4. fewest open cases, then the one assigned longest ago
An unaccepted case escalates to the supervisor after the accept window (sweeper.py).
"""
import json
from datetime import datetime, timedelta, timezone

from . import audit
from .config import ACCEPT_WINDOW_SECONDS
from .db import DB, now_iso

OPEN_STATUSES = ("assigned", "statement_scheduled", "investigating")


def open_case_count(db: DB, officer_id: int) -> int:
    return db.execute(
        f"SELECT COUNT(*) FROM cases WHERE assigned_officer_id = ? AND is_canary = 0 AND status IN ({','.join('?' * len(OPEN_STATUSES))})",
        (officer_id, *OPEN_STATUSES),
    ).fetchone()[0]


def choose_officer(db: DB, station_id: str, is_child: bool, exclude: set[int] | None = None) -> tuple[dict | None, str]:
    """`exclude`: officers who already let this case pass its accept deadline."""
    officers = [dict(r) for r in db.execute(
        "SELECT * FROM users WHERE role = 'officer' AND station_id = ? AND on_duty = 1 AND locked = 0 AND is_honey = 0",
        (station_id,),
    ) if r["id"] not in (exclude or set())]
    if not officers:
        return None, "No officer on duty at this station"
    reasons = []
    women = [o for o in officers if o["gender"] == "F"]
    pool = women or officers
    reasons.append("woman officer" if women else "no woman officer on duty")
    if is_child:
        trained = [o for o in pool if o["child_trained"]]
        if trained:
            pool = trained
            reasons.append("trained for child cases")
    for o in pool:
        o["open_cases"] = open_case_count(db, o["id"])
    pool.sort(key=lambda o: (o["open_cases"], o["last_assigned_at"] or ""))
    chosen = pool[0]
    reasons.append(f"{chosen['open_cases']} open case{'s' if chosen['open_cases'] != 1 else ''}")
    return chosen, ", ".join(reasons).capitalize()


def assign(db: DB, case_id: str, officer: dict, reason: str, actor: dict | None = None) -> None:
    ts = now_iso()
    accept_by = (datetime.now(timezone.utc) + timedelta(seconds=ACCEPT_WINDOW_SECONDS)).isoformat(timespec="seconds")
    db.execute(
        "UPDATE cases SET assigned_officer_id = ?, assigned_at = ?, accepted_at = NULL, accept_by = ?, escalated = 0, "
        "allocation_reason = ?, status = 'assigned', updated_at = ? WHERE id = ?",
        (officer["id"], ts, accept_by, reason, ts, case_id),
    )
    db.execute("UPDATE users SET last_assigned_at = ? WHERE id = ?", (ts, officer["id"]))
    audit.log(db, "case_assigned", actor=actor, case_id=case_id, detail=f"officer={officer['badge']} reason={reason}")


def transfer(db: DB, case_id: str, officer: dict, reason: str, actor: dict | None, by_role: str) -> dict:
    """Move a case to another officer in one transaction (supervisor reassignment, Cyber Cell transfer, automatic
    reassignment). The caller has checked the case is not sealed and the officer is eligible.

    - The old officer loses the case at once: every read checks the assigned officer (and row-level security).
    - Pending and approved reveal requests move to the new officer with their clocks unchanged: an approval with N
      seconds left still has N seconds left. Nothing the old officer merely viewed moves.
    - The case keeps its stage (statement scheduled, investigating); the new officer gets a fresh accept window and,
      until she accepts, sees only category and area while the carried-over reveal clocks keep running.
    - A handover record and an audit entry say from, to, why, what moved and the time left on each reveal.
    """
    now = datetime.now(timezone.utc)
    case = db.execute("SELECT * FROM cases WHERE id = ? FOR UPDATE", (case_id,)).fetchone()
    old = db.execute("SELECT id, badge, display_name FROM users WHERE id = ?", (case["assigned_officer_id"],)).fetchone()         if case["assigned_officer_id"] else None
    moved = []
    for r in db.execute("SELECT * FROM reveals WHERE case_id = ? AND status IN ('pending','approved') ORDER BY id", (case_id,)):
        if r["status"] == "approved" and r["expires_at"] and datetime.fromisoformat(r["expires_at"]) <= now:
            continue  # already over; the lazy expiry marks it
        left = max(0, int((datetime.fromisoformat(r["expires_at"]) - now).total_seconds())) if r["status"] == "approved" else None
        moved.append({"reveal": r["id"], "field": r["field"], "status": r["status"], "seconds_left": left})
    if moved:
        db.execute("UPDATE reveals SET officer_id = ? WHERE id IN (" + ",".join("?" * len(moved)) + ")",
                   (officer["id"], *[m["reveal"] for m in moved]))
    ts = now.isoformat(timespec="seconds")
    accept_by = (now + timedelta(seconds=ACCEPT_WINDOW_SECONDS)).isoformat(timespec="seconds")
    db.execute("UPDATE cases SET assigned_officer_id = ?, assigned_at = ?, accepted_at = NULL, accept_by = ?, escalated = 0, "
               "allocation_reason = ?, updated_at = ? WHERE id = ?", (officer["id"], ts, accept_by, reason, ts, case_id))
    db.execute("UPDATE users SET last_assigned_at = ? WHERE id = ?", (ts, officer["id"]))
    db.execute("INSERT INTO handovers(case_id, from_officer_id, to_officer_id, by_user_id, by_role, reason, moved_json, created_at) "
               "VALUES (?,?,?,?,?,?,?,?)", (case_id, old["id"] if old else None, officer["id"], actor["id"] if actor else None,
                                            by_role, reason, json.dumps(moved), ts))
    summary = "; ".join(f"#{m['reveal']} {m['field']} " + (f"{m['seconds_left']}s left" if m["status"] == "approved" else "pending")
                        for m in moved) or "none"
    audit.log(db, "case_transferred", actor=actor, case_id=case_id,
              detail=f"from={old['badge'] if old else '-'} to={officer['badge']} by={by_role} reveals_moved=[{summary}]"[:600])
    return {"from": dict(old) if old else None, "moved": moved, "accept_by": accept_by}


def allocate(db: DB, case_id: str) -> dict | None:
    case = db.execute("SELECT station_id, is_child FROM cases WHERE id = ?", (case_id,)).fetchone()
    officer, reason = choose_officer(db, case["station_id"], bool(case["is_child"]))
    if officer:
        assign(db, case_id, officer, reason)
    else:
        audit.log(db, "allocation_failed", case_id=case_id, detail=reason)
    return officer


def check_escalations(db: DB) -> None:
    """Escalate assigned cases nobody accepted in time. Runs whenever police screens load (see sweeper.py)."""
    from .sweeper import sweep
    sweep(db)
