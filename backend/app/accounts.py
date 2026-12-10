"""Staff accounts: one-time invites, the first security admin, station import and decoys for real stations.

Nobody signs themselves up as staff. The security admin creates an invite (role, name, badge, station); the person
opens the one-time link, picks a username and password, and the account exists. Links expire (INVITE_TTL_HOURS) and
can be revoked. Only the hash of an invite token is stored.

Command line (from backend/, with DATABASE_URL set):
  python -m app.accounts bootstrap "Full Name"         one-time link for the first security admin
  python -m app.accounts import-stations stations.csv  id,name,city,city_code,pin_prefixes ("560;561")
"""
import csv
import hashlib
import json
import random
import re
import secrets
import sys
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from . import audit, passkeys, vault
from .auth import hash_password, password_problem, require_roles
from .config import BOOTSTRAP_TOKEN, CASE_YEAR, INVITE_TTL_HOURS, PUBLIC_URL
from .db import DB, db_dep, get_db, now_iso
from .intake import next_case_id, reserve_case_number

router = APIRouter(prefix="/api", tags=["accounts"])
security_only = require_roles("security")
USERNAME = re.compile(r"^[a-z][a-z0-9._-]{2,31}$")


def _sha(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _expires(hours: int) -> str:
    return (datetime.now(timezone.utc) + timedelta(hours=hours)).isoformat(timespec="seconds")


def _live(row) -> bool:
    return (row is not None and not row["used_at"] and not row["revoked_at"]
            and datetime.fromisoformat(row["expires_at"]) > datetime.now(timezone.utc))


def security_admin_exists(db: DB) -> bool:
    return db.execute("SELECT 1 FROM users WHERE role = 'security' AND is_honey = 0 LIMIT 1").fetchone() is not None


def create_invite(db: DB, *, role: str, display_name: str, badge: str | None, gender: str | None, station_id: str | None,
                  child_trained: bool, created_by: int | None, purpose: str = "join", token: str | None = None,
                  hours: int = INVITE_TTL_HOURS) -> str:
    token = token or secrets.token_urlsafe(24)
    db.execute(
        "INSERT INTO invites(token_hash, role, display_name, badge, gender, station_id, child_trained, purpose, created_by, "
        "created_at, expires_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (_sha(token), role, display_name, badge, gender, station_id, int(child_trained), purpose, created_by, now_iso(), _expires(hours)),
    )
    audit.log(db, "invite_created", actor={"id": created_by, "role": "security"} if created_by else None,
              detail=f"role={role} station={station_id} purpose={purpose}")
    return token


def ensure_bootstrap_invite() -> None:
    """With BOOTSTRAP_TOKEN set and no security admin yet, that token works as a one-time invite for one."""
    if not BOOTSTRAP_TOKEN:
        return
    if len(BOOTSTRAP_TOKEN) < 24:
        raise RuntimeError("BOOTSTRAP_TOKEN must be at least 24 characters.")
    with get_db() as db:
        if security_admin_exists(db) or db.execute("SELECT 1 FROM invites WHERE token_hash = ?", (_sha(BOOTSTRAP_TOKEN),)).fetchone():
            return
        create_invite(db, role="security", display_name="Security admin", badge=None, gender=None, station_id=None,
                      child_trained=False, created_by=None, purpose="bootstrap", token=BOOTSTRAP_TOKEN, hours=24)


# Security admin: invites and staff list --------------------------------------------------------------------------

class InviteIn(BaseModel):
    role: str = Field(pattern="^(officer|supervisor|security)$")
    display_name: str = Field(min_length=2, max_length=80)
    badge: str | None = Field(default=None, max_length=20)
    gender: str | None = Field(default=None, pattern="^(F|M|X)$")
    station_id: str | None = Field(default=None, max_length=20)
    child_trained: bool = False


def _invite_out(r) -> dict:
    state = "used" if r["used_at"] else "revoked" if r["revoked_at"] else "open" if _live(r) else "expired"
    return {k: r[k] for k in ("id", "role", "display_name", "badge", "gender", "station_id", "created_at", "expires_at")} | {
        "child_trained": bool(r["child_trained"]), "state": state}


@router.post("/admin/invites")
def new_invite(body: InviteIn, user: dict = Depends(security_only), db: DB = Depends(db_dep, scope="function")):
    if body.role in ("officer", "supervisor"):
        if not body.station_id or not db.execute("SELECT 1 FROM stations WHERE id = ?", (body.station_id,)).fetchone():
            raise HTTPException(400, "Choose the station this person works at.")
    elif body.station_id:
        raise HTTPException(400, "Security admins do not belong to a station.")
    if body.badge and db.execute("SELECT 1 FROM users WHERE badge = ?", (body.badge.strip(),)).fetchone():
        raise HTTPException(409, "Someone already has this badge number.")
    token = create_invite(db, role=body.role, display_name=body.display_name.strip(), badge=(body.badge or "").strip() or None,
                          gender=body.gender, station_id=body.station_id, child_trained=body.child_trained, created_by=user["id"])
    # The link is shown once, to the admin who made it. Only its hash is stored.
    return {"link": f"{PUBLIC_URL}/invite/{token}", "token": token, "expires_in_hours": INVITE_TTL_HOURS}


@router.get("/admin/invites")
def list_invites(user: dict = Depends(security_only), db: DB = Depends(db_dep, scope="function")):
    return [_invite_out(r) for r in db.execute("SELECT * FROM invites WHERE purpose = 'join' ORDER BY id DESC LIMIT 200")]


@router.post("/admin/invites/{invite_id}/revoke")
def revoke_invite(invite_id: int, user: dict = Depends(security_only), db: DB = Depends(db_dep, scope="function")):
    r = db.execute("SELECT * FROM invites WHERE id = ?", (invite_id,)).fetchone()
    if not _live(r):
        raise HTTPException(409, "This invite is no longer open.")
    db.execute("UPDATE invites SET revoked_at = ? WHERE id = ?", (now_iso(), invite_id))
    audit.log(db, "invite_revoked", actor=user, detail=f"invite={invite_id}")
    return _invite_out(db.execute("SELECT * FROM invites WHERE id = ?", (invite_id,)).fetchone())


@router.get("/admin/staff")
def list_staff(user: dict = Depends(security_only), db: DB = Depends(db_dep, scope="function")):
    rows = db.execute("SELECT u.id, u.username, u.display_name, u.role, u.badge, u.station_id, u.locked, u.created_at, "
                      "(SELECT COUNT(*) FROM passkeys p WHERE p.user_id = u.id) AS passkeys "
                      "FROM users u WHERE u.role IN ('officer','supervisor','security') AND u.is_honey = 0 ORDER BY u.role, u.display_name")
    return [dict(r) | {"locked": bool(r["locked"])} for r in rows]


@router.get("/admin/stations")
def list_stations(user: dict = Depends(security_only), db: DB = Depends(db_dep, scope="function")):
    return [dict(r) for r in db.execute("SELECT id, name, city FROM stations ORDER BY city, name")]


# The invited person ------------------------------------------------------------------------------------------------

class AcceptIn(BaseModel):
    username: str | None = Field(default=None, max_length=32)  # not used for a re-enrolment link
    password: str | None = Field(default=None, max_length=128)


def _open_invite(db: DB, token: str):
    r = db.execute("SELECT * FROM invites WHERE token_hash = ?", (_sha(token),)).fetchone()
    if not _live(r) or (r["purpose"] == "bootstrap" and security_admin_exists(db)):
        raise HTTPException(404, "This invite link is not valid. It may have expired or already been used.")
    return r


@router.get("/invites/{token}")
def view_invite(token: str, db: DB = Depends(db_dep, scope="function")):
    r = _open_invite(db, token)
    station = db.execute("SELECT name FROM stations WHERE id = ?", (r["station_id"],)).fetchone() if r["station_id"] else None
    return {"role": r["role"], "display_name": r["display_name"], "badge": r["badge"], "station": station["name"] if station else None,
            "expires_at": r["expires_at"], "bootstrap": r["purpose"] == "bootstrap", "reenrol": r["purpose"] == "reenrol"}


@router.post("/invites/{token}/accept")
def accept_invite(token: str, body: AcceptIn, db: DB = Depends(db_dep, scope="function")):
    """Step 1: check the chosen username and password (new staff) and return the passkey set-up request.
    Nothing is created yet: the account exists only once the passkey is set up (step 2)."""
    r = _open_invite(db, token)
    if r["purpose"] == "reenrol":
        u = db.execute("SELECT username, display_name FROM users WHERE id = ?", (r["user_id"],)).fetchone()
        return passkeys.registration_options(db, purpose="invite", user_name=u["username"], display_name=u["display_name"],
                                             invite_id=r["id"])
    username = (body.username or "").strip().lower()
    if not USERNAME.match(username):
        raise HTTPException(400, "Usernames are 3-32 characters: small letters, digits, dot, dash or underscore, starting with a letter.")
    if db.execute("SELECT 1 FROM users WHERE username = ?", (username,)).fetchone():
        raise HTTPException(409, "This username is taken. Choose another.")
    problem = password_problem(body.password or "", username)
    if problem:
        raise HTTPException(400, problem)
    return passkeys.registration_options(db, purpose="invite", user_name=username, display_name=r["display_name"], invite_id=r["id"],
                                         data={"username": username, "password_hash": hash_password(body.password)})


@router.post("/invites/{token}/passkey")
def finish_invite(token: str, body: passkeys.Ceremony, db: DB = Depends(db_dep, scope="function")):
    """Step 2: the passkey is checked; then the account is created (or, for re-enrolment, its passkeys replaced)."""
    db.execute("SELECT pg_advisory_xact_lock(hashtext(?))", (_sha(token),))  # one use per link, even when clicked twice
    r = _open_invite(db, token)
    ch = passkeys.take_challenge(db, body.challenge_id, "invite")
    if ch["invite_id"] != r["id"]:
        raise HTTPException(400, "This passkey request has expired. Start again.")
    cred = passkeys.verify_registration(ch, body.credential)
    if r["purpose"] == "reenrol":
        uid = r["user_id"]
        db.execute("DELETE FROM passkeys WHERE user_id = ?", (uid,))  # the lost device's passkey stops working
        db.execute("DELETE FROM sessions WHERE user_id = ?", (uid,))
        passkeys.store_passkey(db, uid, cred)
        db.execute("UPDATE invites SET used_at = ?, used_by_user_id = ? WHERE id = ?", (now_iso(), uid, r["id"]))
        audit.log(db, "passkey_reenrolled", actor={"id": uid, "role": r["role"]}, detail=f"invite={r['id']}")
        u = db.execute("SELECT username FROM users WHERE id = ?", (uid,)).fetchone()
        return {"ok": True, "username": u["username"]}
    data = json.loads(ch["data"])
    if db.execute("SELECT 1 FROM users WHERE username = ?", (data["username"],)).fetchone():
        raise HTTPException(409, "This username is taken. Choose another.")
    uid = db.execute(
        "INSERT INTO users(role, username, password_hash, display_name, badge, gender, station_id, child_trained, created_at) "
        "VALUES (?,?,?,?,?,?,?,?,?) RETURNING id",
        (r["role"], data["username"], data["password_hash"], r["display_name"], r["badge"], r["gender"], r["station_id"],
         r["child_trained"], now_iso()),
    ).lastrowid
    passkeys.store_passkey(db, uid, cred)
    db.execute("UPDATE invites SET used_at = ?, used_by_user_id = ? WHERE id = ?", (now_iso(), uid, r["id"]))
    audit.log(db, "account_created", actor={"id": uid, "role": r["role"]}, detail=f"invite={r['id']} purpose={r['purpose']}")
    return {"ok": True, "username": data["username"]}


@router.post("/admin/staff/{user_id}/reenrol")
def reenrol(user_id: int, user: dict = Depends(security_only), db: DB = Depends(db_dep, scope="function")):
    """Recovery for a lost or replaced device: a one-time link that sets up a new passkey and removes the old ones."""
    u = db.execute("SELECT * FROM users WHERE id = ? AND role IN ('officer','supervisor','security') AND is_honey = 0",
                   (user_id,)).fetchone()
    if not u:
        raise HTTPException(404, "Not found")
    db.execute("UPDATE invites SET revoked_at = ? WHERE user_id = ? AND purpose = 'reenrol' AND used_at IS NULL AND revoked_at IS NULL",
               (now_iso(), user_id))
    token = create_invite(db, role=u["role"], display_name=u["display_name"], badge=u["badge"], gender=u["gender"],
                          station_id=u["station_id"], child_trained=bool(u["child_trained"]), created_by=user["id"],
                          purpose="reenrol", hours=24)
    db.execute("UPDATE invites SET user_id = ? WHERE token_hash = ?", (user_id, _sha(token)))
    return {"link": f"{PUBLIC_URL}/invite/{token}", "token": token, "expires_in_hours": 24}


# Stations and decoys --------------------------------------------------------------------------------------------

def import_stations(db: DB, rows: list[dict]) -> int:
    count = 0
    for row in rows:
        sid, name, city = row["id"].strip(), row["name"].strip(), row["city"].strip()
        code = row["city_code"].strip().upper()
        prefixes = ",".join(p.strip() for p in re.split(r"[;,]", row["pin_prefixes"]) if p.strip())
        if not (sid and name and city and re.fullmatch(r"[A-Z]{3}", code) and re.fullmatch(r"\d{3}(,\d{3})*", prefixes)):
            raise ValueError(f"Bad station row: {row}")
        db.execute("INSERT INTO stations(id, name, city, city_code, pin_prefixes) VALUES (?,?,?,?,?) "
                   "ON CONFLICT (id) DO UPDATE SET name = excluded.name, city = excluded.city, city_code = excluded.city_code, "
                   "pin_prefixes = excluded.pin_prefixes", (sid, name, city, code, prefixes))
        count += 1
    audit.log(db, "stations_imported", detail=f"count={count}")
    return count


# Invented identities for decoy cases at real stations. Every value is synthetic.
_FIRST = ["Asha", "Bhavana", "Chitra", "Deepa", "Farah", "Gauri", "Harini", "Isha", "Jyothi", "Kiran", "Leela", "Madhu",
          "Nandini", "Pallavi", "Rekha", "Sapna", "Tanvi", "Usha", "Vidya", "Yamini"]
_LAST = ["Acharya", "Bhat", "Chawla", "Dutta", "Ghosh", "Joshi", "Kamath", "Menon", "Naik", "Pillai", "Rao", "Saxena"]


def ensure_decoys() -> int:
    """Every station gets a decoy case, in every mode. No honest workflow lists or opens one, so any read is an alarm.
    Returns how many were created."""
    made = 0
    with get_db() as db:
        stations = db.execute("SELECT s.* FROM stations s WHERE NOT EXISTS "
                              "(SELECT 1 FROM cases c WHERE c.station_id = s.id AND c.is_canary = 1) ORDER BY s.id").fetchall()
        for s in stations:
            rnd = random.SystemRandom()
            first, last = rnd.choice(_FIRST), rnd.choice(_LAST)
            case_id = next_case_id(db, s["city_code"])
            reserve_case_number(db, case_id)
            ts = now_iso()
            prefix = s["pin_prefixes"].split(",")[0]
            db.execute(
                "INSERT INTO cases(id, status, category, is_child, language, station_id, area, incident_date, narrative_tokenized, "
                "is_canary, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,1,?,?)",
                (case_id, "investigating", "sexual_offence", 0, "en", s["id"], s["city"], f"{CASE_YEAR}-09-12",
                 "[SURVIVOR_NAME] reported an assault near [PLACE] on [DATE].", ts, ts),
            )
            vault.put_fields(db, case_id, {"name": f"{first} {last}", "phone": f"9000{rnd.randrange(100000, 999999)}",
                                           "address": f"{rnd.randrange(2, 90)}, {rnd.randrange(1, 12)}th Cross, {s['city']}",
                                           "pincode": f"{prefix}{rnd.randrange(100, 999)}", "age": str(rnd.randrange(19, 40))})
            made += 1
        if made:
            audit.log(db, "decoys_created", detail=f"count={made}")
    return made


def main(argv: list[str]) -> int:
    from .db import init_schema
    init_schema()
    if len(argv) >= 2 and argv[0] == "bootstrap":
        with get_db() as db:
            if security_admin_exists(db):
                print("A security admin already exists. Ask them for an invite.")
                return 1
            token = create_invite(db, role="security", display_name=argv[1], badge=None, gender=None, station_id=None,
                                  child_trained=False, created_by=None, purpose="bootstrap", hours=24)
        print(f"Open this link within 24 hours to create the first security admin:\n  {PUBLIC_URL}/invite/{token}")
        return 0
    if len(argv) >= 2 and argv[0] == "import-stations":
        with open(argv[1], newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        with get_db() as db:
            n = import_stations(db, rows)
        print(f"Imported {n} stations; created {ensure_decoys()} decoy cases.")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
