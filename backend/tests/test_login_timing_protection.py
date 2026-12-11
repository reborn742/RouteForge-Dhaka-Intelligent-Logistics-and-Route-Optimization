
from app.core.security import get_password_hash
from app.models.user import User
from app.api.v1.endpoints import auth as auth_endpoint


def test_unknown_account_uses_dummy_password_hash(
    unauthenticated_client,
    monkeypatch,
):
    verified_hashes = []

    def fake_verify_password(plain_password, hashed_password):
        verified_hashes.append(hashed_password)
        return False

    monkeypatch.setattr(
        auth_endpoint,
        "verify_password",
        fake_verify_password,
    )

    response = unauthenticated_client.post(
        "/api/v1/auth/token",
        data={
            "username": "unknown-timing@example.com",
            "password": "WrongPassword123!",
        },
    )

    assert response.status_code == 401
    assert len(verified_hashes) == 1
    assert verified_hashes[0] == auth_endpoint.DUMMY_PASSWORD_HASH


def test_inactive_account_still_verifies_password(
    unauthenticated_client,
    testing_session_local,
    monkeypatch,
):
    password_hash = get_password_hash("CorrectPassword123!")

    with testing_session_local() as db:
        user = User(
            email="inactive-timing@example.com",
            full_name="Inactive Timing User",
            password_hash=password_hash,
            role="viewer",
            is_active=False,
        )
        db.add(user)
        db.commit()

    verified_hashes = []

    def fake_verify_password(plain_password, hashed_password):
        verified_hashes.append(hashed_password)
        return True

    monkeypatch.setattr(
        auth_endpoint,
        "verify_password",
        fake_verify_password,
    )

    response = unauthenticated_client.post(
        "/api/v1/auth/token",
        data={
            "username": "inactive-timing@example.com",
            "password": "CorrectPassword123!",
        },
    )

    assert response.status_code == 401
    assert verified_hashes == [password_hash]
