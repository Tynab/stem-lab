from __future__ import annotations

import hashlib
import secrets
from datetime import UTC, datetime, timedelta

import jwt
from pwdlib import PasswordHash

from app.core.config import Settings

password_hash = PasswordHash.recommended()
ALGORITHM = "HS256"


def hash_password(password: str) -> str:
    return password_hash.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    return password_hash.verify(password, hashed)


# Verified against when the email is unknown, so login takes the same time either way.
DUMMY_PASSWORD_HASH = password_hash.hash(secrets.token_urlsafe(16))


def create_access_token(user_id: str, token_version: int, settings: Settings) -> tuple[str, int]:
    seconds = settings.access_token_minutes * 60
    now = datetime.now(UTC)
    payload = {
        "sub": user_id,
        "ver": token_version,
        "type": "access",
        "iat": now,
        "exp": now + timedelta(seconds=seconds),
    }
    return jwt.encode(payload, settings.secret_key, algorithm=ALGORITHM), seconds


def decode_access_token(token: str, settings: Settings) -> tuple[str, int]:
    """Return (user id, token version) from a valid access token."""
    payload = jwt.decode(
        token,
        settings.secret_key,
        algorithms=[ALGORITHM],
        options={"require": ["exp", "iat", "sub"]},
    )
    if payload.get("type") != "access" or not payload.get("sub") or not isinstance(payload.get("ver"), int):
        raise jwt.InvalidTokenError("Invalid token type.")
    return str(payload["sub"]), payload["ver"]


def create_refresh_token() -> str:
    return secrets.token_urlsafe(48)


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
