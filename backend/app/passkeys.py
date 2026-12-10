"""Passkeys (WebAuthn) for staff: the second step of every staff sign-in.

- Platform authenticators only (the phone or laptop's own fingerprint, face or PIN), user verification required.
- The signature counter must go up. A counter that goes backwards means a copied passkey: refused, and the security
  admin gets a high alert.
- A lost device is handled by a re-enrolment link from the security admin (accounts.py), which replaces every
  passkey the person had and ends their sessions.
- The honey account never gets a passkey: it signs straight in to an empty view, as before.
- Demo mode only: accounts without a passkey (the demo staff) still use the on-screen code.
"""
import json
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from webauthn import (generate_authentication_options, generate_registration_options, options_to_json,
                      verify_authentication_response, verify_registration_response)
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url, parse_authenticator_data
from webauthn.helpers.structs import (AuthenticatorAttachment, AuthenticatorSelectionCriteria, PublicKeyCredentialDescriptor,
                                      ResidentKeyRequirement, UserVerificationRequirement)

from . import audit
from .auth import create_session, current_user, public_user
from .config import WEBAUTHN_ORIGINS, WEBAUTHN_RP_ID
from .db import DB, db_dep, now_iso
from .security import raise_alert

router = APIRouter(prefix="/api/auth/passkeys", tags=["passkeys"])
CHALLENGE_SECONDS = 300
RP_NAME = "Kavach"


class Ceremony(BaseModel):
    challenge_id: str = Field(min_length=8, max_length=64)
    credential: dict


def has_passkey(db: DB, user_id: int) -> bool:
    return db.execute("SELECT 1 FROM passkeys WHERE user_id = ? LIMIT 1", (user_id,)).fetchone() is not None


def _new_challenge(db: DB, purpose: str, challenge: bytes, user_id: int | None = None, invite_id: int | None = None,
                   data: dict | None = None) -> str:
    cid = secrets.token_urlsafe(24)
    expires = (datetime.now(timezone.utc) + timedelta(seconds=CHALLENGE_SECONDS)).isoformat(timespec="seconds")
    db.execute("INSERT INTO webauthn_challenges(id, purpose, user_id, invite_id, challenge, data, expires_at) VALUES (?,?,?,?,?,?,?)",
               (cid, purpose, user_id, invite_id, challenge, json.dumps(data) if data else None, expires))
    return cid


def take_challenge(db: DB, cid: str, purpose: str):
    r = db.execute("SELECT * FROM webauthn_challenges WHERE id = ? AND purpose = ? FOR UPDATE", (cid, purpose)).fetchone()
    if not r or r["used"] or datetime.fromisoformat(r["expires_at"]) <= datetime.now(timezone.utc):
        raise HTTPException(400, "This passkey request has expired. Start again.")
    db.execute("UPDATE webauthn_challenges SET used = 1 WHERE id = ?", (cid,))
    return r


def registration_options(db: DB, *, purpose: str, user_name: str, display_name: str, user_id: int | None = None,
                         invite_id: int | None = None, data: dict | None = None) -> dict:
    existing = []
    if user_id:
        existing = [PublicKeyCredentialDescriptor(id=base64url_to_bytes(r["credential_id"]))
                    for r in db.execute("SELECT credential_id FROM passkeys WHERE user_id = ?", (user_id,))]
    opts = generate_registration_options(
        rp_id=WEBAUTHN_RP_ID, rp_name=RP_NAME, user_name=user_name, user_display_name=display_name,
        user_id=secrets.token_bytes(16), exclude_credentials=existing,
        authenticator_selection=AuthenticatorSelectionCriteria(
            authenticator_attachment=AuthenticatorAttachment.PLATFORM,
            resident_key=ResidentKeyRequirement.PREFERRED,
            user_verification=UserVerificationRequirement.REQUIRED),
    )
    cid = _new_challenge(db, purpose, opts.challenge, user_id=user_id, invite_id=invite_id, data=data)
    return {"challenge_id": cid, "options": json.loads(options_to_json(opts))}


def verify_registration(row, credential: dict) -> dict:
    try:
        v = verify_registration_response(credential=credential, expected_challenge=bytes(row["challenge"]),
                                         expected_rp_id=WEBAUTHN_RP_ID, expected_origin=WEBAUTHN_ORIGINS,
                                         require_user_verification=True)
    except Exception as e:  # any malformed or mismatched response
        raise HTTPException(400, "The passkey could not be set up. Try again.") from e
    transports = credential.get("response", {}).get("transports") or []
    return {"credential_id": bytes_to_base64url(v.credential_id), "public_key": v.credential_public_key,
            "sign_count": v.sign_count, "transports": ",".join(str(t) for t in transports)[:120]}


def store_passkey(db: DB, user_id: int, cred: dict) -> None:
    if db.execute("SELECT 1 FROM passkeys WHERE credential_id = ?", (cred["credential_id"],)).fetchone():
        raise HTTPException(409, "This passkey is already registered.")
    db.execute("INSERT INTO passkeys(user_id, credential_id, public_key, sign_count, transports, created_at) VALUES (?,?,?,?,?,?)",
               (user_id, cred["credential_id"], cred["public_key"], cred["sign_count"], cred["transports"], now_iso()))


def login_options(db: DB, user_id: int) -> dict:
    creds = [PublicKeyCredentialDescriptor(id=base64url_to_bytes(r["credential_id"]))
             for r in db.execute("SELECT credential_id FROM passkeys WHERE user_id = ?", (user_id,))]
    opts = generate_authentication_options(rp_id=WEBAUTHN_RP_ID, allow_credentials=creds,
                                           user_verification=UserVerificationRequirement.REQUIRED)
    cid = _new_challenge(db, "login", opts.challenge, user_id=user_id)
    return {"challenge_id": cid, "method": "passkey", "options": json.loads(options_to_json(opts))}


@router.post("/verify")
def verify_login(body: Ceremony, request: Request, db: DB = Depends(db_dep, scope="function")):
    """Second step of staff sign-in: the passkey assertion. Returns a session."""
    row = take_challenge(db, body.challenge_id, "login")
    key = db.execute("SELECT * FROM passkeys WHERE credential_id = ? AND user_id = ?",
                     (str(body.credential.get("id", ""))[:600], row["user_id"])).fetchone()
    user = dict(db.execute("SELECT * FROM users WHERE id = ?", (row["user_id"],)).fetchone())
    if not key:
        audit.log(db, "login_failed", actor=user, detail="unknown passkey")
        db.commit()
        raise HTTPException(401, "This passkey is not registered for this account.")
    try:
        counter = parse_authenticator_data(base64url_to_bytes(body.credential["response"]["authenticatorData"])).sign_count
    except Exception as e:
        raise HTTPException(400, "The passkey response could not be read.") from e
    if key["sign_count"] and counter <= key["sign_count"]:
        raise_alert(db, "passkey", "high",
                    f"Passkey counter went backwards for {user['display_name']} ({user.get('badge') or user['id']}): possible copied passkey",
                    actor=user, request=request, target=user.get("username"))
        audit.log(db, "passkey_counter_rejected", actor=user, detail=f"passkey={key['id']} stored={key['sign_count']} got={counter}")
        db.commit()
        raise HTTPException(401, "This passkey was refused. Contact the security admin.")
    try:
        v = verify_authentication_response(credential=body.credential, expected_challenge=bytes(row["challenge"]),
                                           expected_rp_id=WEBAUTHN_RP_ID, expected_origin=WEBAUTHN_ORIGINS,
                                           credential_public_key=bytes(key["public_key"]),
                                           credential_current_sign_count=key["sign_count"], require_user_verification=True)
    except Exception as e:
        audit.log(db, "login_failed", actor=user, detail="passkey check failed")
        db.commit()
        raise HTTPException(401, "The passkey check failed. Try again.") from e
    if user["locked"]:
        raise HTTPException(423, "This account is locked. Contact the security admin.")
    db.execute("UPDATE passkeys SET sign_count = ?, last_used_at = ? WHERE id = ?", (v.new_sign_count, now_iso(), key["id"]))
    token, expires = create_session(db, user)
    audit.log(db, "login", actor=user, detail="passkey")
    return {"token": token, "expires_at": expires, "user": public_user(db, user)}


# A signed-in staff member adds a passkey (in demo mode, the demo staff can try it this way) -------------------

def _staff(user: dict = Depends(current_user)) -> dict:
    if user["role"] not in ("officer", "supervisor", "security") or user["is_honey"]:
        raise HTTPException(403, "You do not have access to this.")
    return user


@router.get("")
def my_passkeys(user: dict = Depends(_staff), db: DB = Depends(db_dep, scope="function")):
    return [dict(r) for r in db.execute("SELECT id, created_at, last_used_at FROM passkeys WHERE user_id = ? ORDER BY id", (user["id"],))]


@router.post("/options")
def add_options(user: dict = Depends(_staff), db: DB = Depends(db_dep, scope="function")):
    return registration_options(db, purpose="add", user_name=user["username"], display_name=user["display_name"], user_id=user["id"])


@router.post("")
def add_passkey(body: Ceremony, user: dict = Depends(_staff), db: DB = Depends(db_dep, scope="function")):
    row = take_challenge(db, body.challenge_id, "add")
    if row["user_id"] != user["id"]:
        raise HTTPException(400, "This passkey request has expired. Start again.")
    store_passkey(db, user["id"], verify_registration(row, body.credential))
    audit.log(db, "passkey_added", actor=user)
    return {"ok": True}
