
import logging
from datetime import datetime, timedelta, timezone

from app.core.security import get_password_hash
from app.models.login_throttle import LoginThrottle
from app.models.user import User


def create_login_user(
    testing_session_local,
    email="login-test@example.com",
    password="CorrectPassword123!",
    is_active=True,
):
    with testing_session_local() as db:
        user = User(
            email=email,
            full_name="Login Test User",
            password_hash=get_password_hash(password),
            role="viewer",
            is_active=is_active,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return user.id


def attempt_login(client, email, password):
    return client.post(
        "/api/v1/auth/token",
        data={
            "username": email,
            "password": password,
        },
    )


def get_security_events(caplog, event_name):
    return [
        record
        for record in caplog.records
        if record.name == "routeforge"
        and getattr(record, "event", None) == event_name
    ]


def test_email_ip_limit_blocks_after_five_failures(client):
    for _ in range(5):
        response = attempt_login(
            client,
            "unknown@example.com",
            "WrongPassword123!",
        )
        assert response.status_code == 401

    blocked_response = attempt_login(
        client,
        "unknown@example.com",
        "WrongPassword123!",
    )

    assert blocked_response.status_code == 429
    assert blocked_response.json()["detail"] == (
        "Too many login attempts. Try again later."
    )

    retry_after = int(blocked_response.headers["retry-after"])
    assert 0 < retry_after <= 900


def test_ip_limit_blocks_attempts_across_different_accounts(client):
    for index in range(30):
        response = attempt_login(
            client,
            f"unknown-{index}@example.com",
            "WrongPassword123!",
        )
        assert response.status_code == 401

    blocked_response = attempt_login(
        client,
        "another-unknown@example.com",
        "WrongPassword123!",
    )

    assert blocked_response.status_code == 429


def test_successful_login_clears_email_ip_counter(
    client,
    testing_session_local,
):
    email = "successful-login@example.com"
    password = "CorrectPassword123!"

    create_login_user(
        testing_session_local,
        email=email,
        password=password,
    )

    for _ in range(4):
        response = attempt_login(
            client,
            email,
            "WrongPassword123!",
        )
        assert response.status_code == 401

    successful_response = attempt_login(
        client,
        email,
        password,
    )

    assert successful_response.status_code == 200
    assert "access_token" in successful_response.json()

    for _ in range(5):
        response = attempt_login(
            client,
            email,
            "WrongPassword123!",
        )
        assert response.status_code == 401

    blocked_response = attempt_login(
        client,
        email,
        "WrongPassword123!",
    )

    assert blocked_response.status_code == 429


def test_expired_email_ip_lockout_allows_login_again(
    client,
    testing_session_local,
):
    email = "expired-lockout@example.com"
    password = "CorrectPassword123!"

    create_login_user(
        testing_session_local,
        email=email,
        password=password,
    )

    for _ in range(5):
        response = attempt_login(
            client,
            email,
            "WrongPassword123!",
        )
        assert response.status_code == 401

    blocked_response = attempt_login(
        client,
        email,
        password,
    )
    assert blocked_response.status_code == 429

    expired_at = datetime.now(timezone.utc) - timedelta(seconds=1)

    with testing_session_local() as db:
        throttle = (
            db.query(LoginThrottle)
            .filter(
                LoginThrottle.scope == "email_ip",
            )
            .one()
        )

        throttle.locked_until = expired_at
        db.commit()

    successful_response = attempt_login(
        client,
        email,
        password,
    )

    assert successful_response.status_code == 200
    assert "access_token" in successful_response.json()

    with testing_session_local() as db:
        throttle = (
            db.query(LoginThrottle)
            .filter(
                LoginThrottle.scope == "email_ip",
            )
            .one()
        )

        assert throttle.failure_count == 0
        assert throttle.locked_until is None


def test_login_errors_do_not_reveal_account_existence(
    client,
    testing_session_local,
):
    email = "existing-login@example.com"

    create_login_user(
        testing_session_local,
        email=email,
    )

    wrong_password_response = attempt_login(
        client,
        email,
        "WrongPassword123!",
    )

    unknown_user_response = attempt_login(
        client,
        "nonexistent-login@example.com",
        "WrongPassword123!",
    )

    assert wrong_password_response.status_code == 401
    assert unknown_user_response.status_code == 401

    assert (
        wrong_password_response.json()["detail"]
        == unknown_user_response.json()["detail"]
    )


def test_inactive_user_cannot_login(
    client,
    testing_session_local,
):
    email = "inactive-login@example.com"
    password = "CorrectPassword123!"

    create_login_user(
        testing_session_local,
        email=email,
        password=password,
        is_active=False,
    )

    response = attempt_login(client, email, password)

    assert response.status_code == 401
    assert response.json()["detail"] == "Incorrect email or password."


def test_throttle_records_do_not_store_raw_identifiers(
    client,
    testing_session_local,
):
    email = "private-login@example.com"

    attempt_login(
        client,
        email,
        "WrongPassword123!",
    )

    with testing_session_local() as db:
        records = db.query(LoginThrottle).all()

        assert len(records) == 2

        for record in records:
            assert email not in record.key_hash
            assert "testclient" not in record.key_hash
            assert len(record.key_hash) == 64


def test_successful_login_is_logged_without_credentials(
    client,
    testing_session_local,
    caplog,
):
    email = "logged-success@example.com"
    password = "CorrectPassword123!"

    user_id = create_login_user(
        testing_session_local,
        email=email,
        password=password,
    )

    caplog.set_level(logging.INFO, logger="routeforge")

    response = attempt_login(client, email, password)

    assert response.status_code == 200

    events = get_security_events(
        caplog,
        "auth_login_success",
    )

    assert len(events) == 1

    record = events[0]
    assert record.user_id == user_id
    assert record.role == "viewer"
    assert record.request_id

    log_content = str(record.__dict__)
    assert email not in log_content
    assert password not in log_content
    assert response.json()["access_token"] not in log_content


def test_failed_login_is_logged_without_account_identifiers(
    client,
    caplog,
):
    email = "private-failed-login@example.com"
    password = "WrongPassword123!"

    caplog.set_level(logging.INFO, logger="routeforge")

    response = attempt_login(client, email, password)

    assert response.status_code == 401

    events = get_security_events(
        caplog,
        "auth_login_failed",
    )

    assert len(events) == 1

    record = events[0]
    assert record.request_id

    log_content = str(record.__dict__)
    assert email not in log_content
    assert password not in log_content
    assert "testclient" not in log_content


def test_login_lockout_and_rate_limit_events_are_logged(
    client,
    caplog,
):
    email = "private-lockout@example.com"
    password = "WrongPassword123!"

    caplog.set_level(logging.INFO, logger="routeforge")

    for _ in range(5):
        response = attempt_login(client, email, password)
        assert response.status_code == 401

    lockout_events = get_security_events(
        caplog,
        "auth_login_lockout",
    )

    assert len(lockout_events) == 1

    blocked_response = attempt_login(
        client,
        email,
        password,
    )

    assert blocked_response.status_code == 429

    rate_limit_events = get_security_events(
        caplog,
        "auth_login_rate_limited",
    )

    assert len(rate_limit_events) == 1

    for record in lockout_events + rate_limit_events:
        assert record.request_id

        log_content = str(record.__dict__)
        assert email not in log_content
        assert password not in log_content
        assert "testclient" not in log_content
