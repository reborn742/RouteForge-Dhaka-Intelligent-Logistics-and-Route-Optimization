import pytest
from sqlalchemy.exc import IntegrityError

from app.models.dispatch import DispatchRun
from app.models.fleet import Vehicle
from app.models.operator_vehicle_assignment import OperatorVehicleAssignment
from app.models.user import User


def create_operator(testing_session_local, email):
    with testing_session_local() as db:
        operator = User(
            email=email,
            full_name="Lifecycle Test Operator",
            password_hash="test-hash",
            role="operator",
            is_active=True,
        )
        db.add(operator)
        db.commit()
        db.refresh(operator)
        return operator.id


def create_vehicle(testing_session_local, registration):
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


def create_ready_dispatch(testing_session_local, vehicle_id):
    with testing_session_local() as db:
        dispatch = DispatchRun(
            vehicle_id=vehicle_id,
            status="ready",
            start_latitude=23.7806,
            start_longitude=90.4070,
        )
        db.add(dispatch)
        db.commit()


def test_deactivating_operator_revokes_active_assignments(
    client,
    testing_session_local,
):
    operator_id = create_operator(
        testing_session_local,
        "deactivate.lifecycle@example.com",
    )
    vehicle_id = create_vehicle(
        testing_session_local,
        "LIFECYCLE-001",
    )
    assignment_id = create_assignment(
        testing_session_local,
        operator_id,
        vehicle_id,
    )

    response = client.patch(
        f"/api/v1/users/{operator_id}",
        json={"is_active": False},
    )

    assert response.status_code == 200
    assert response.json()["is_active"] is False

    with testing_session_local() as db:
        assignment = db.get(OperatorVehicleAssignment, assignment_id)
        assert assignment is not None
        assert assignment.revoked_at is not None


def test_changing_operator_role_revokes_active_assignments(
    client,
    testing_session_local,
):
    operator_id = create_operator(
        testing_session_local,
        "rolechange.lifecycle@example.com",
    )
    vehicle_id = create_vehicle(
        testing_session_local,
        "LIFECYCLE-002",
    )
    assignment_id = create_assignment(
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
        assignment = db.get(OperatorVehicleAssignment, assignment_id)
        assert assignment is not None
        assert assignment.revoked_at is not None


def test_operator_assignments_are_not_revoked_during_active_dispatch(
    client,
    testing_session_local,
):
    operator_id = create_operator(
        testing_session_local,
        "active.lifecycle@example.com",
    )
    vehicle_id = create_vehicle(
        testing_session_local,
        "LIFECYCLE-003",
    )
    assignment_id = create_assignment(
        testing_session_local,
        operator_id,
        vehicle_id,
    )
    create_ready_dispatch(testing_session_local, vehicle_id)

    response = client.patch(
        f"/api/v1/users/{operator_id}",
        json={"is_active": False},
    )

    assert response.status_code == 409

    with testing_session_local() as db:
        operator = db.get(User, operator_id)
        assignment = db.get(OperatorVehicleAssignment, assignment_id)

        assert operator.is_active is True
        assert assignment.revoked_at is None


def test_database_rejects_two_active_operators_for_one_vehicle(
    testing_session_local,
):
    first_operator_id = create_operator(
        testing_session_local,
        "first.database@example.com",
    )
    second_operator_id = create_operator(
        testing_session_local,
        "second.database@example.com",
    )
    vehicle_id = create_vehicle(
        testing_session_local,
        "DATABASE-001",
    )

    with testing_session_local() as db:
        db.add(
            OperatorVehicleAssignment(
                user_id=first_operator_id,
                vehicle_id=vehicle_id,
            )
        )
        db.commit()

    with testing_session_local() as db:
        db.add(
            OperatorVehicleAssignment(
                user_id=second_operator_id,
                vehicle_id=vehicle_id,
            )
        )

        with pytest.raises(IntegrityError):
            db.commit()

        db.rollback()


def test_revoked_assignment_allows_vehicle_reassignment(
    testing_session_local,
):
    first_operator_id = create_operator(
        testing_session_local,
        "former.database@example.com",
    )
    second_operator_id = create_operator(
        testing_session_local,
        "replacement.database@example.com",
    )
    vehicle_id = create_vehicle(
        testing_session_local,
        "DATABASE-002",
    )

    old_assignment_id = create_assignment(
        testing_session_local,
        first_operator_id,
        vehicle_id,
    )

    with testing_session_local() as db:
        old_assignment = db.get(
            OperatorVehicleAssignment,
            old_assignment_id,
        )
        old_assignment.revoked_at = __import__("datetime").datetime.now(
            __import__("datetime").timezone.utc
        )
        db.commit()

    with testing_session_local() as db:
        new_assignment = OperatorVehicleAssignment(
            user_id=second_operator_id,
            vehicle_id=vehicle_id,
        )
        db.add(new_assignment)
        db.commit()

        assert new_assignment.id is not None