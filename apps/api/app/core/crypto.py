"""Field encryption, token hashing and signed values."""

import base64
import hashlib
import hmac
import json
import os
import time
from typing import Any

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import LargeBinary
from sqlalchemy.engine import Dialect
from sqlalchemy.types import TypeDecorator

from app.core.config import get_settings


def encrypt(plain: str, aad: str) -> bytes:
    key = base64.b64decode(get_settings().field_encryption_key.get_secret_value())
    nonce = os.urandom(12)
    return nonce + AESGCM(key).encrypt(nonce, plain.encode(), aad.encode())


def decrypt(blob: bytes, aad: str) -> str:
    key = base64.b64decode(get_settings().field_encryption_key.get_secret_value())
    return AESGCM(key).decrypt(blob[:12], blob[12:], aad.encode()).decode()


class Encrypted(TypeDecorator[str]):
    """AES-256-GCM column. The field name is bound in, so values can't be swapped (SEC-03)."""

    impl = LargeBinary
    cache_ok = True

    def __init__(self, field: str) -> None:
        super().__init__()
        self.field = field

    def process_bind_param(self, value: str | None, dialect: Dialect) -> bytes | None:
        return None if value is None else encrypt(value, self.field)

    def process_result_value(self, value: bytes | None, dialect: Dialect) -> str | None:
        return None if value is None else decrypt(value, self.field)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _mac(message: str, purpose: str) -> str:
    secret = get_settings().session_secret.get_secret_value().encode()
    return hmac.new(secret, f"{purpose}:{message}".encode(), hashlib.sha256).hexdigest()


def sign(data: dict[str, Any], purpose: str, ttl_seconds: int) -> str:
    """Return a tamper-proof, expiring string. The content is signed, not hidden."""
    body = json.dumps({**data, "exp": int(time.time()) + ttl_seconds}, separators=(",", ":"))
    encoded = base64.urlsafe_b64encode(body.encode()).decode().rstrip("=")
    return f"{encoded}.{_mac(encoded, purpose)}"


def unsign(value: str, purpose: str) -> dict[str, Any] | None:
    encoded, _, mac = value.partition(".")
    if not hmac.compare_digest(mac.encode(), _mac(encoded, purpose).encode()):
        return None
    data: dict[str, Any] = json.loads(base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)))
    return data if data["exp"] > time.time() else None


def csrf_for(session_cookie: str) -> str:
    return _mac(session_cookie, "csrf")


__all__ = [
    "Encrypted",
    "InvalidTag",
    "csrf_for",
    "decrypt",
    "encrypt",
    "sign",
    "token_hash",
    "unsign",
]
