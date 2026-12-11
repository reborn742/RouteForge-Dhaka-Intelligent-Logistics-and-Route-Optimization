from sqlalchemy import select

from app.models.audit_log import AuditLog
from app.models.fleet import Vehicle
from app.models.operator_vehicle_assignment import OperatorVehicleAssignment
from app.models.user import User
from app.core.security import get_password_hash


def _audit_events(testing_session_local, resource_type, resource_id):
    with testing_session_local() as db:
        return db.scalars(
            select(AuditLog)
            .where(
                AuditLog.resource_type == resource_type,
                AuditLog.resource_id == str(resource_id),
            )
            .order_by(AuditLog.id)
        ).all()


def _create_operator(testing_session_local, email="operator-audit@test.local"):
    with testing_session_local() as db:
        operator = User(
            email=email,
            full_name="Audit Test Operator",
            password_hash=get_password_hash("TestPassword123!"),
            role="operator",
            is_active=True,
        )
        db.add(operator)
        db.commit()
        db.refresh(operator)
        return operator.id


def _create_vehicle(testing_session_local, registration):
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


def _create_assignment(testing_session_local, user_id, vehicle_id):
    with testing_session_local() as db:
        assignment = OperatorVehicleAssignment(
            user_id=user_id,
            vehicle_id=vehicle_id,
        )
        db.add(assignment)
        db.commit()
        db.refresh(assignment)
        return assignment.id


def test_vehicle_create_and_update_are_audited(
    client,
    testing_session_local,
):
    create_response = client.post(
        "/api/v1/fleet/vehicles",
        json={
            "registration_number": "AUDIT-VEHICLE-001",
            "vehicle_type": "van",
            "payload_capacity_kg": 1200,
        },
    )

    assert create_response.status_code == 201
    vehicle_id = create_response.json()["id"]

    update_response = client.patch(
        f"/api/v1/fleet/vehicles/{vehicle_id}",
        json={"status": "maintenance"},
    )

    assert update_response.status_code == 200

    events = _audit_events(
        testing_session_local,
        "vehicle",
        vehicle_id,
    )

    assert [event.action for event in events] == [
        "vehicle.created",
        "vehicle.updated",
    ]
    assert events[0].details == {
        "vehicle_type": "van",
        "payload_capacity_kg": 1200,
        "status": "active",
    }
    assert events[1].details == {
        "changed_fields": ["status"],
        "status": "maintenance",
    }


def test_operator_assignment_create_and_revoke_are_audited(
    client,
    testing_session_local,
):
    operator_id = _create_operator(
        testing_session_local,
        "assignment-audit@test.local",
    )
    vehicle_id = _create_vehicle(
        testing_session_local,
        "AUDIT-ASSIGNMENT-001",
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

    revoke_response = client.post(
        f"/api/v1/operator-assignments/{assignment_id}/revoke"
    )

    assert revoke_response.status_code == 200

    events = _audit_events(
        testing_session_local,
        "operator_assignment",
        assignment_id,
    )

    assert [event.action for event in events] == [
        "operator_assignment.created",
        "operator_assignment.revoked",
    ]
    assert events[0].details == {
        "user_id": operator_id,
        "vehicle_id": vehicle_id,
    }
    assert events[1].details == {
        "user_id": operator_id,
        "vehicle_id": vehicle_id,
    }


def test_user_create_update_and_password_reset_are_audited(
    client,
    testing_session_local,
):
    email = "user-audit-target@test.local"

    create_response = client.post(
        "/api/v1/users",
        json={
            "email": email,
            "full_name": "Audit Target",
            "password": "StrongPassword123!",
            "role": "viewer",
        },
    )

    assert create_response.status_code == 201
    user_id = create_response.json()["id"]

    update_response = client.patch(
        f"/api/v1/users/{user_id}",
        json={"role": "dispatcher"},
    )

    assert update_response.status_code == 200

    reset_response = client.post(
        f"/api/v1/users/{user_id}/password",
        json={"new_password": "NewStrongPassword456!"},
    )

    assert reset_response.status_code == 204

    events = _audit_events(
        testing_session_local,
        "user",
        user_id,
    )

    assert [event.action for event in events] == [
        "user.created",
        "user.updated",
        "user.password_reset",
    ]

    assert events[0].details == {
        "role": "viewer",
        "is_active": True,
    }

    assert events[1].details == {
        "changed_fields": ["role"],
        "previous_role": "viewer",
        "new_role": "dispatcher",
        "previous_is_active": True,
        "new_is_active": True,
        "token_version_incremented": True,
        "revoked_assignment_count": 0,
    }

    assert events[2].details == {
        "token_version_incremented": True,
    }

    serialized_details = repr(
        [event.details for event in events]
    )

    assert email not in serialized_details
    assert "StrongPassword123!" not in serialized_details
    assert "NewStrongPassword456!" not in serialized_details
    assert "password_hash" not in serialized_details


def test_user_role_change_audits_automatic_assignment_revocation(
    client,
    testing_session_local,
):
    operator_id = _create_operator(
        testing_session_local,
        "automatic-revoke-audit@test.local",
    )
    vehicle_id = _create_vehicle(
        testing_session_local,
        "AUDIT-AUTO-REVOKE-001",
    )
    assignment_id = _create_assignment(
        testing_session_local,
        operator_id,
        vehicle_id,
    )

    response = client.patch(
        f"/api/v1/users/{operator_id}",
        json={"role": "viewer"},
    )

    assert response.status_code == 200
    assert response.json()["role"] == "viewer"

    with testing_session_local() as db:
        assignment = db.get(
            OperatorVehicleAssignment,
            assignment_id,
        )
        assert assignment is not None
        assert assignment.revoked_at is not None

    assignment_events = _audit_events(
        testing_session_local,
        "operator_assignment",
        assignment_id,
    )

    assert len(assignment_events) == 1
    assert assignment_events[0].action == "operator_assignment.revoked"
    assert assignment_events[0].details == {
        "user_id": operator_id,
        "vehicle_id": vehicle_id,
        "reason": "operator_access_removed",
    }

    user_events = _audit_events(
        testing_session_local,
        "user",
        operator_id,
    )

    assert len(user_events) == 1
    assert user_events[0].action == "user.updated"
    assert user_events[0].details["revoked_assignment_count"] == 1


def test_failed_vehicle_update_does_not_create_audit_event(
    client,
    testing_session_local,
):
    create_response = client.post(
        "/api/v1/fleet/vehicles",
        json={
            "registration_number": "AUDIT-VEHICLE-FAILED-001",
            "vehicle_type": "van",
            "payload_capacity_kg": 1000,
        },
    )

    assert create_response.status_code == 201
    vehicle_id = create_response.json()["id"]

    failed_response = client.patch(
        f"/api/v1/fleet/vehicles/{vehicle_id}",
        json={"vehicle_type": None},
    )

    assert failed_response.status_code == 422

    events = _audit_events(
        testing_session_local,
        "vehicle",
        vehicle_id,
    )

    assert [event.action for event in events] == [
        "vehicle.created",
    ]