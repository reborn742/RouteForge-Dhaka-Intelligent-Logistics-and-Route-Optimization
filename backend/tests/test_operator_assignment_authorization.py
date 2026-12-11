
from fastapi.testclient import TestClient

from app.core.security import create_access_token, get_password_hash
from app.models.fleet import Vehicle
from app.models.operator_vehicle_assignment import OperatorVehicleAssignment
from app.models.user import User


def create_user(
    testing_session_local,
    email: str,
    role: str,
) -> int:
    with testing_session_local() as db:
        user = User(
            email=email,
            full_name=f"Test {role.title()}",
            password_hash=get_password_hash("TestPassword123!"),
            role=role,
            is_active=True,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return user.id


def create_role_client(
    api_app,
    testing_session_local,
    role: str,
) -> TestClient:
    user_id = create_user(
        testing_session_local,
        f"{role}@assignment-auth.test",
        role,
    )
    token = create_access_token(subject=user_id)

    return TestClient(
        api_app,
        headers={"Authorization": f"Bearer {token}"},
    )


def create_vehicle(
    testing_session_local,
    registration_number: str,
) -> int:
    with testing_session_local() as db:
        vehicle = Vehicle(
            registration_number=registration_number,
            vehicle_type="van",
            payload_capacity_kg=1000,
            status="active",
        )
        db.add(vehicle)
        db.commit()
        db.refresh(vehicle)
        return vehicle.id


def create_assignment(
    testing_session_local,
    user_id: int,
    vehicle_id: int,
) -> int:
    with testing_session_local() as db:
        assignment = OperatorVehicleAssignment(
            user_id=user_id,
            vehicle_id=vehicle_id,
        )
        db.add(assignment)
        db.commit()
        db.refresh(assignment)
        return assignment.id


def test_admin_can_list_create_and_revoke_operator_assignments(
    client,
    testing_session_local,
):
    operator_id = create_user(
        testing_session_local,
        "admin-created-operator@assignment-auth.test",
        "operator",
    )
    vehicle_id = create_vehicle(
        testing_session_local,
        "ADMIN-ASSIGNMENT-AUTH-001",
    )

    create_response = client.post(
        "/api/v1/operator-assignments",
        json={
            "user_id": operator_id,
            "vehicle_id": vehicle_id,
        },
    )

    assert create_response.status_code == 201
    assignment_id = create_response.json()["id"]

    list_response = client.get(
        "/api/v1/operator-assignments"
    )

    assert list_response.status_code == 200
    assert any(
        item["id"] == assignment_id
        for item in list_response.json()
    )

    revoke_response = client.post(
        f"/api/v1/operator-assignments/{assignment_id}/revoke"
    )

    assert revoke_response.status_code == 200
    assert revoke_response.json()["revoked_at"] is not None


def test_admin_can_list_empty_operator_assignments(client):
    response = client.get("/api/v1/operator-assignments")

    assert response.status_code == 200
    assert response.json() == []


def test_non_admin_roles_cannot_list_operator_assignments(
    api_app,
    testing_session_local,
):
    for role in ("dispatcher", "viewer", "operator"):
        with create_role_client(
            api_app,
            testing_session_local,
            role,
        ) as role_client:
            response = role_client.get(
                "/api/v1/operator-assignments"
            )

        assert response.status_code == 403, (
            f"{role} unexpectedly accessed operator assignments"
        )


def test_non_admin_roles_cannot_create_operator_assignments(
    api_app,
    testing_session_local,
):
    operator_id = create_user(
        testing_session_local,
        "target-operator@assignment-auth.test",
        "operator",
    )
    vehicle_id = create_vehicle(
        testing_session_local,
        "NONADMIN-CREATE-AUTH-001",
    )

    payload = {
        "user_id": operator_id,
        "vehicle_id": vehicle_id,
    }

    for role in ("dispatcher", "viewer", "operator"):
        with create_role_client(
            api_app,
            testing_session_local,
            role,
        ) as role_client:
            response = role_client.post(
                "/api/v1/operator-assignments",
                json=payload,
            )

        assert response.status_code == 403, (
            f"{role} unexpectedly created an operator assignment"
        )


def test_non_admin_roles_cannot_revoke_operator_assignments(
    api_app,
    testing_session_local,
):
    operator_id = create_user(
        testing_session_local,
        "revoke-target@assignment-auth.test",
        "operator",
    )
    vehicle_id = create_vehicle(
        testing_session_local,
        "NONADMIN-REVOKE-AUTH-001",
    )
    assignment_id = create_assignment(
        testing_session_local,
        operator_id,
        vehicle_id,
    )

    for role in ("dispatcher", "viewer", "operator"):
        with create_role_client(
            api_app,
            testing_session_local,
            role,
        ) as role_client:
            response = role_client.post(
                f"/api/v1/operator-assignments/{assignment_id}/revoke"
            )

        assert response.status_code == 403, (
            f"{role} unexpectedly revoked an operator assignment"
        )

    with testing_session_local() as db:
        assignment = db.get(
            OperatorVehicleAssignment,
            assignment_id,
        )
        assert assignment is not None
        assert assignment.revoked_at is None
