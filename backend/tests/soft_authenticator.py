"""A software passkey for tests: produces real WebAuthn responses (attestation "none", ES256 signatures), so the
server checks them exactly as it would a phone's or laptop's. Test use only."""
import base64
import hashlib
import json
import os
import struct

import cbor2
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec

ORIGIN = "http://localhost:5173"
RP_ID = "localhost"


def b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


class SoftAuthenticator:
    def __init__(self, user_verified: bool = True):
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.credential_id = os.urandom(32)
        self.counter = 0
        self.user_verified = user_verified

    def _flags(self, attested: bool) -> bytes:
        return bytes([0x01 | (0x04 if self.user_verified else 0) | (0x40 if attested else 0)])

    def create(self, options: dict, origin: str = ORIGIN) -> dict:
        client = json.dumps({"type": "webauthn.create", "challenge": options["challenge"], "origin": origin, "crossOrigin": False}).encode()
        nums = self.key.public_key().public_numbers()
        cose = cbor2.dumps({1: 2, 3: -7, -1: 1, -2: nums.x.to_bytes(32, "big"), -3: nums.y.to_bytes(32, "big")})
        self.counter += 1
        auth = (hashlib.sha256(options["rp"]["id"].encode()).digest() + self._flags(True) + struct.pack(">I", self.counter)
                + bytes(16) + struct.pack(">H", len(self.credential_id)) + self.credential_id + cose)
        att = cbor2.dumps({"fmt": "none", "attStmt": {}, "authData": auth})
        return {"id": b64u(self.credential_id), "rawId": b64u(self.credential_id), "type": "public-key",
                "authenticatorAttachment": "platform", "clientExtensionResults": {},
                "response": {"clientDataJSON": b64u(client), "attestationObject": b64u(att), "transports": ["internal"]}}

    def get(self, options: dict, origin: str = ORIGIN, counter: int | None = None) -> dict:
        client = json.dumps({"type": "webauthn.get", "challenge": options["challenge"], "origin": origin, "crossOrigin": False}).encode()
        if counter is None:
            self.counter += 1
            counter = self.counter
        auth = hashlib.sha256(options["rpId"].encode()).digest() + self._flags(False) + struct.pack(">I", counter)
        sig = self.key.sign(auth + hashlib.sha256(client).digest(), ec.ECDSA(hashes.SHA256()))
        return {"id": b64u(self.credential_id), "rawId": b64u(self.credential_id), "type": "public-key",
                "authenticatorAttachment": "platform", "clientExtensionResults": {},
                "response": {"clientDataJSON": b64u(client), "authenticatorData": b64u(auth), "signature": b64u(sig), "userHandle": None}}
