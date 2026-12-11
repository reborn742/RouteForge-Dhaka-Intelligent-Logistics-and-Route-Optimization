
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from pwdlib import PasswordHash

from app.core.config import get_settings


password_hash = PasswordHash.recommended()


def get_password_hash(password: str) -> str:
    """Hash a plaintext password using the recommended Argon2 configuration."""
    return password_hash.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plaintext password against its stored hash."""
    return password_hash.verify(plain_password, hashed_password)


def create_access_token(
    subject: str | int,
    expires_delta: timedelta | None = None,
    *,
    token_version: int = 0,
) -> str:
    """Create a signed JWT access token for a specific user token version."""
    settings = get_settings()

    if not settings.jwt_secret_key:
        raise RuntimeError("JWT_SECRET_KEY is not configured.")

    if len(settings.jwt_secret_key) < 32:
        raise RuntimeError("JWT_SECRET_KEY must contain at least 32 characters.")

    if isinstance(token_version, bool) or not isinstance(token_version, int):
        raise ValueError("token_version must be a non-negative integer.")

    if token_version < 0:
        raise ValueError("token_version must be a non-negative integer.")

    if not str(subject):
        raise ValueError("subject must not be empty.")

    now = datetime.now(timezone.utc)
    expire = now + (
        expires_delta
        if expires_delta is not None
        else timedelta(minutes=settings.access_token_expire_minutes)
    )

    payload: dict[str, Any] = {
        "sub": str(subject),
        "exp": expire,
        "iat": now,
        "ver": token_version,
    }

    return jwt.encode(
        payload,
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )


def decode_access_token(token: str) -> dict[str, Any] | None:
    """Decode and validate a JWT access token and its token-version claim."""
    settings = get_settings()

    if not settings.jwt_secret_key or len(settings.jwt_secret_key) < 32:
        raise RuntimeError("A valid JWT_SECRET_KEY is not configured.")

    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
            options={
                "require": ["exp", "iat", "sub"],
            },
        )
    except jwt.InvalidTokenError:
        return None

    if not isinstance(payload.get("sub"), str) or not payload["sub"]:
        return None

    # Tokens issued before token-version support are treated as version zero.
    token_version = payload.get("ver", 0)

    if (
        isinstance(token_version, bool)
        or not isinstance(token_version, int)
        or token_version < 0
    ):
        return None

    payload["ver"] = token_version

    return payload
