"""Field-level encryption for the identity vault (AES-256-GCM) and keyed lookup hashes.

Keys never live in the database or the repository. In production they come from the environment
(KAVACH_VAULT_KEY, KAVACH_LOOKUP_KEY, KAVACH_EVIDENCE_KEY: base64 of 32 random bytes), so a copied database alone is unreadable and the
same keys survive every redeploy. In demo mode only, a missing key is created as a file in KAVACH_KEYS_DIR.
Each ciphertext is bound to its row through associated data, so it cannot be swapped onto another case.

Generate a key:  python -c "import os, base64; print(base64.b64encode(os.urandom(32)).decode())"
"""
import base64
import binascii
import hashlib
import hmac
import os
from functools import lru_cache

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .config import DEMO_MODE, KEYS_DIR

KEY_ID = "vault-k1"
KEY_ENV = {"vault.key": "KAVACH_VAULT_KEY", "lookup.key": "KAVACH_LOOKUP_KEY", "evidence.key": "KAVACH_EVIDENCE_KEY"}


class MissingKey(RuntimeError):
    pass


def load_key(name: str) -> bytes:
    env = KEY_ENV.get(name)
    raw = os.environ.get(env) if env else None
    if raw:
        try:
            key = base64.b64decode(raw, validate=True)
        except binascii.Error as e:
            raise MissingKey(f"{env} is not valid base64") from e
    elif DEMO_MODE:
        KEYS_DIR.mkdir(parents=True, exist_ok=True)
        path = KEYS_DIR / name
        if not path.exists():
            path.write_bytes(os.urandom(32))
        key = path.read_bytes()
    else:
        raise MissingKey(f"{env or name} is not set. Production keys must come from the environment (see docs/configuration.md).")
    if len(key) != 32:
        raise MissingKey(f"Key {env or name} must be 32 bytes")
    return key


def check_keys() -> None:
    """Called at start-up so a missing key stops the server at once instead of failing on the first complaint."""
    _aead()
    _lookup_key()
    _evidence_aead()


@lru_cache(maxsize=1)
def _aead() -> AESGCM:
    return AESGCM(load_key("vault.key"))


@lru_cache(maxsize=1)
def _lookup_key() -> bytes:
    return load_key("lookup.key")


def encrypt(plaintext: bytes, aad: str) -> tuple[bytes, bytes]:
    nonce = os.urandom(12)
    return nonce, _aead().encrypt(nonce, plaintext, aad.encode("utf-8"))


def decrypt(nonce: bytes, ciphertext: bytes, aad: str) -> bytes:
    return _aead().decrypt(bytes(nonce), bytes(ciphertext), aad.encode("utf-8"))


def encrypt_text(text: str, aad: str) -> tuple[bytes, bytes]:
    return encrypt(text.encode("utf-8"), aad)


def decrypt_text(nonce: bytes, ciphertext: bytes, aad: str) -> str:
    return decrypt(nonce, ciphertext, aad).decode("utf-8")


@lru_cache(maxsize=1)
def _evidence_aead() -> AESGCM:
    """Camera evidence has its own key, separate from the identity vault: whoever holds one cannot read the other."""
    return AESGCM(load_key("evidence.key"))


def encrypt_evidence(data: bytes, aad: str) -> tuple[bytes, bytes]:
    nonce = os.urandom(12)
    return nonce, _evidence_aead().encrypt(nonce, data, aad.encode("utf-8"))


def decrypt_evidence(nonce: bytes, ciphertext: bytes, aad: str) -> bytes:
    return _evidence_aead().decrypt(bytes(nonce), bytes(ciphertext), aad.encode("utf-8"))


def lookup_hash(value: str) -> str:
    """Keyed hash for finding a record by a secret value (e.g. phone) without storing the value."""
    return hmac.new(_lookup_key(), value.encode("utf-8"), hashlib.sha256).hexdigest()
