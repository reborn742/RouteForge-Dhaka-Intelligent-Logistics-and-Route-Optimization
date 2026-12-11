
from fastapi.testclient import TestClient

from app.core.security import create_access_token, get_password_hash
from app.models.dispatch import DispatchRun
from app.models.fleet import Vehicle
from app.models.operator_vehicle_assignment import OperatorVehicleAssignment
from app.models.user import User


def create_user(
    testing_session_local,
    *,
    email="operator@example.com",
    role="operator",
    is_active=True,
):
    with testing_session_local() as db:
        user = User(
            email=email,
            full_name="Test User",
            password_hash=get_password_hash("TestPassword123!"),
            role=role,
            is_active=is_active,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return user.id


def create_vehicle(testing_session_local, registration="TEST-001"):
    with testing_session_local() as db:
        vehicle = Vehicle(
            registration_number=registration,
            vehicle_type="van",
            payload_capacity_kg=1000,
            status="active",
        )
        db.add(vehicle)
        db.commit()
        db.refresh(vehicle)
        return vehicle.id


def create_assignment(testing_session_local, user_id, vehicle_id):
    with testing_session_local() as db:
        assignment = OperatorVehicleAssignment(
            user_id=user_id,
            vehicle_id=vehicle_id,
        )
        db.add(assignment)
        db.commit()
        db.refresh(assignment)
        return assignment.id


def create_active_dispatch(testing_session_local, vehicle_id):
    with testing_session_local() as db:
        dispatch = DispatchRun(
            vehicle_id=vehicle_id,
            status="ready",
            start_latitude=23.7806,
            start_longitude=90.4070,
        )
        db.add(dispatch)
        db.commit()
        db.refresh(dispatch)
        return dispatch.id


def authenticated_client(api_app, user_id):
    token = create_access_token(subject=user_id)
    return TestClient(
        api_app,
        headers={"Authorization": f"Bearer {token}"},
    )


def login_for_token(client, email, password):
    response = client.post(
        "/api/v1/auth/token",
        data={
            "username": email,
            "password": password,
        },
    )

    assert response.status_code == 200
    return response.json()["access_token"]


def profile_with_token(client, token):
    return client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )


def test_user_management_requires_authentication(unauthenticated_client):
    response = unauthenticated_client.get("/api/v1/users")

    assert response.status_code == 401


def test_non_admin_cannot_manage_users(api_app, testing_session_local):
    dispatcher_id = create_user(
        testing_session_local,
        email="dispatcher@example.com",
        role="dispatcher",
    )
    dispatcher_client = authenticated_client(api_app, dispatcher_id)

    response = dispatcher_client.get("/api/v1/users")

    assert response.status_code == 403


def test_admin_can_create_user_and_new_user_can_login(client):
    response = client.post(
        "/api/v1/users",
        json={
            "email": "NEW.OPERATOR@EXAMPLE.COM",
            "full_name": "New Operator",
            "password": "StrongPassword123!",
            "role": "operator",
        },
    )

    assert response.status_code == 201
    created_user = response.json()

    assert created_user["email"] == "new.operator@example.com"
    assert created_user["full_name"] == "New Operator"
    assert created_user["role"] == "operator"
    assert created_user["is_active"] is True
    assert "password" not in created_user
    assert "password_hash" not in created_user

    login_response = client.post(
        "/api/v1/auth/token",
        data={
            "username": "new.operator@example.com",
            "password": "StrongPassword123!",
        },
    )

    assert login_response.status_code == 200
    token = login_response.json()["access_token"]

    profile_response = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert profile_response.status_code == 200
    assert profile_response.json()["email"] == "new.operator@example.com"


def test_duplicate_user_email_returns_conflict(client):
    payload = {
        "email": "duplicate@example.com",
        "full_name": "Duplicate User",
        "password": "StrongPassword123!",
        "role": "viewer",
    }

    first_response = client.post("/api/v1/users", json=payload)
    second_response = client.post("/api/v1/users", json=payload)

    assert first_response.status_code == 201
    assert second_response.status_code == 409


def test_admin_can_filter_users(client):
    response = client.get(
        "/api/v1/users",
        params={"role": "admin", "active": "true"},
    )

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["role"] == "admin"


def test_last_active_admin_cannot_be_deactivated(client):
    response = client.patch(
        "/api/v1/users/1",
        json={"is_active": False},
    )

    assert response.status_code == 409
    assert "last active administrator" in response.json()["detail"].lower()


def test_operator_cannot_be_deactivated_during_active_dispatch(
    client,
    testing_session_local,
):
    operator_id = create_user(testing_session_local)
    vehicle_id = create_vehicle(testing_session_local)
    create_assignment(testing_session_local, operator_id, vehicle_id)
    create_active_dispatch(testing_session_local, vehicle_id)

    response = client.patch(
        f"/api/v1/users/{operator_id}",
        json={"is_active": False},
    )

    assert response.status_code == 409

    with testing_session_local() as db:
        operator = db.get(User, operator_id)
        assert operator.is_active is True


def test_vehicle_can_only_have_one_active_operator_assignment(
    client,
    testing_session_local,
):
    first_operator_id = create_user(
        testing_session_local,
        email="first.operator@example.com",
    )
    second_operator_id = create_user(
        testing_session_local,
        email="second.operator@example.com",
    )
    vehicle_id = create_vehicle(testing_session_local)

    first_response = client.post(
        "/api/v1/operator-assignments",
        json={
            "user_id": first_operator_id,
            "vehicle_id": vehicle_id,
        },
    )

    second_response = client.post(
        "/api/v1/operator-assignments",
        json={
            "user_id": second_operator_id,
            "vehicle_id": vehicle_id,
        },
    )

    assert first_response.status_code == 201
    assert second_response.status_code == 409


def test_assignment_cannot_be_revoked_during_active_dispatch(
    client,
    testing_session_local,
):
    operator_id = create_user(testing_session_local)
    vehicle_id = create_vehicle(testing_session_local)
    assignment_id = create_assignment(
        testing_session_local,
        operator_id,
        vehicle_id,
    )
    create_active_dispatch(testing_session_local, vehicle_id)

    response = client.post(
        f"/api/v1/operator-assignments/{assignment_id}/revoke"
    )

    assert response.status_code == 409

    with testing_session_local() as db:
        assignment = db.get(OperatorVehicleAssignment, assignment_id)
        assert assignment.revoked_at is None


def test_assignment_revocation_preserves_history(
    client,
    testing_session_local,
):
    operator_id = create_user(testing_session_local)
    vehicle_id = create_vehicle(testing_session_local)
    assignment_id = create_assignment(
        testing_session_local,
        operator_id,
        vehicle_id,
    )

    response = client.post(
        f"/api/v1/operator-assignments/{assignment_id}/revoke"
    )

    assert response.status_code == 200
    assert response.json()["revoked_at"] is not None

    history_response = client.get(
        "/api/v1/operator-assignments",
        params={
            "vehicle_id": vehicle_id,
            "include_revoked": "true",
        },
    )

    assert history_response.status_code == 200
    assert len(history_response.json()) == 1
    assert history_response.json()[0]["id"] == assignment_id
    assert history_response.json()[0]["revoked_at"] is not None


def test_password_reset_invalidates_existing_access_token(
    api_app,
    client,
    testing_session_local,
):
    user_id = create_user(
        testing_session_local,
        email="password.reset@example.com",
        role="viewer",
    )

    old_token = login_for_token(
        client,
        "password.reset@example.com",
        "TestPassword123!",
    )

    before_reset = profile_with_token(
        api_app_client := TestClient(api_app),
        old_token,
    )
    assert before_reset.status_code == 200

    reset_response = client.post(
        f"/api/v1/users/{user_id}/password",
        json={"new_password": "NewStrongPassword456!"},
    )

    assert reset_response.status_code == 204

    old_token_response = profile_with_token(api_app_client, old_token)
    assert old_token_response.status_code == 401

    new_token = login_for_token(
        client,
        "password.reset@example.com",
        "NewStrongPassword456!",
    )

    new_token_response = profile_with_token(api_app_client, new_token)
    assert new_token_response.status_code == 200

    old_password_response = client.post(
        "/api/v1/auth/token",
        data={
            "username": "password.reset@example.com",
            "password": "TestPassword123!",
        },
    )
    assert old_password_response.status_code == 401


def test_role_change_invalidates_existing_access_token(
    api_app,
    client,
    testing_session_local,
):
    user_id = create_user(
        testing_session_local,
        email="role.change@example.com",
        role="operator",
    )

    old_token = login_for_token(
        client,
        "role.change@example.com",
        "TestPassword123!",
    )

    user_client = TestClient(api_app)

    before_change = profile_with_token(user_client, old_token)
    assert before_change.status_code == 200
    assert before_change.json()["role"] == "operator"

    update_response = client.patch(
        f"/api/v1/users/{user_id}",
        json={"role": "viewer"},
    )

    assert update_response.status_code == 200
    assert update_response.json()["role"] == "viewer"

    old_token_response = profile_with_token(user_client, old_token)
    assert old_token_response.status_code == 401

    new_token = login_for_token(
        client,
        "role.change@example.com",
        "TestPassword123!",
    )

    new_token_response = profile_with_token(user_client, new_token)
    assert new_token_response.status_code == 200
    assert new_token_response.json()["role"] == "viewer"


def test_account_deactivation_invalidates_existing_access_token(
    api_app,
    client,
    testing_session_local,
):
    user_id = create_user(
        testing_session_local,
        email="deactivate@example.com",
        role="viewer",
    )

    old_token = login_for_token(
        client,
        "deactivate@example.com",
        "TestPassword123!",
    )

    user_client = TestClient(api_app)

    before_deactivation = profile_with_token(user_client, old_token)
    assert before_deactivation.status_code == 200

    update_response = client.patch(
        f"/api/v1/users/{user_id}",
        json={"is_active": False},
    )

    assert update_response.status_code == 200
    assert update_response.json()["is_active"] is False

    old_token_response = profile_with_token(user_client, old_token)
    assert old_token_response.status_code == 401

    login_response = client.post(
        "/api/v1/auth/token",
        data={
            "username": "deactivate@example.com",
            "password": "TestPassword123!",
        },
    )

    assert login_response.status_code == 401


def test_unchanged_account_keeps_valid_access_token(
    api_app,
    client,
    testing_session_local,
):
    create_user(
        testing_session_local,
        email="unchanged@example.com",
        role="viewer",
    )

    token = login_for_token(
        client,
        "unchanged@example.com",
        "TestPassword123!",
    )

    user_client = TestClient(api_app)

    first_response = profile_with_token(user_client, token)
    assert first_response.status_code == 200

    second_response = profile_with_token(user_client, token)
    assert second_response.status_code == 200
