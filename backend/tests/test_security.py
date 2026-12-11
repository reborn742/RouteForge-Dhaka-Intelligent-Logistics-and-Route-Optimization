
from datetime import datetime, timedelta, timezone

import jwt

from app.core.config import get_settings
from app.core.security import create_access_token, decode_access_token


def encode_test_token(payload, secret=None):
    settings = get_settings()

    return jwt.encode(
        payload,
        secret or settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )


def test_created_access_token_decodes_successfully():
    token = create_access_token(subject=123, token_version=2)

    payload = decode_access_token(token)

    assert payload is not None
    assert payload["sub"] == "123"
    assert payload["ver"] == 2
    assert "exp" in payload
    assert "iat" in payload


def test_token_without_expiration_is_rejected():
    now = datetime.now(timezone.utc)

    token = encode_test_token(
        {
            "sub": "123",
            "iat": now,
            "ver": 0,
        }
    )

    assert decode_access_token(token) is None


def test_token_without_issued_at_is_rejected():
    now = datetime.now(timezone.utc)

    token = encode_test_token(
        {
            "sub": "123",
            "exp": now + timedelta(minutes=10),
            "ver": 0,
        }
    )

    assert decode_access_token(token) is None


def test_expired_token_is_rejected():
    token = create_access_token(
        subject=123,
        expires_delta=timedelta(seconds=-1),
    )

    assert decode_access_token(token) is None


def test_token_with_invalid_signature_is_rejected():
    settings = get_settings()
    now = datetime.now(timezone.utc)

    token = encode_test_token(
        {
            "sub": "123",
            "iat": now,
            "exp": now + timedelta(minutes=10),
            "ver": 0,
        },
        secret="A" * 64,
    )

    assert settings.jwt_secret_key != "A" * 64
    assert decode_access_token(token) is None


def test_token_with_invalid_version_claim_is_rejected():
    now = datetime.now(timezone.utc)

    token = encode_test_token(
        {
            "sub": "123",
            "iat": now,
            "exp": now + timedelta(minutes=10),
            "ver": True,
        }
    )

    assert decode_access_token(token) is None


def test_token_without_version_claim_defaults_to_zero():
    now = datetime.now(timezone.utc)

    token = encode_test_token(
        {
            "sub": "123",
            "iat": now,
            "exp": now + timedelta(minutes=10),
        }
    )

    payload = decode_access_token(token)

    assert payload is not None
    assert payload["ver"] == 0


def test_malformed_token_is_rejected():
    assert decode_access_token("not-a-valid-jwt") is None
