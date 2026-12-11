
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.security import create_access_token, get_password_hash
from app.models.delivery import Delivery
from app.models.delivery_assignment import DeliveryAssignment
from app.models.dispatch import DispatchRun
from app.models.fleet import Vehicle
from app.models.operator_vehicle_assignment import OperatorVehicleAssignment
from app.models.route_stop import RouteStop
from app.models.user import User


def create_role_client(
    api_app,
    testing_session_local,
    role: str,
) -> TestClient:
    """Create an authenticated test client for a specific role."""

    with testing_session_local() as db:
        user = User(
            email=f"{role}@routeforge.test",
            full_name=f"Test {role.title()}",
            password_hash=get_password_hash("TestPassword123!"),
            role=role,
            is_active=True,
        )
        db.add(user)
        db.commit()
        db.refresh(user)

        token = create_access_token(subject=user.id)

    return TestClient(
        api_app,
        headers={"Authorization": f"Bearer {token}"},
    )


def create_dispatch_run(
    testing_session_local,
    operator_email: str,
    registration_number: str,
    assign_operator: bool = True,
) -> int:
    """Create a vehicle and dispatch run, optionally assigning the operator."""

    with testing_session_local() as db:
        operator = db.scalar(
            select(User).where(User.email == operator_email)
        )
        assert operator is not None

        vehicle = Vehicle(
            registration_number=registration_number,
            vehicle_type="van",
            payload_capacity_kg=1000,
            status="active",
        )
        db.add(vehicle)
        db.flush()

        run = DispatchRun(
            vehicle_id=vehicle.id,
            status="draft",
            start_latitude=23.7925,
            start_longitude=90.4078,
        )
        db.add(run)
        db.flush()

        if assign_operator:
            db.add(
                OperatorVehicleAssignment(
                    user_id=operator.id,
                    vehicle_id=vehicle.id,
                )
            )

        db.commit()
        return run.id


def create_executable_dispatch(
    testing_session_local,
    operator_email: str,
    registration_number: str,
) -> dict[str, int]:
    """Create a valid in-progress dispatch with one delivery and two stops."""

    with testing_session_local() as db:
        operator = db.scalar(
            select(User).where(User.email == operator_email)
        )
        assert operator is not None

        vehicle = Vehicle(
            registration_number=registration_number,
            vehicle_type="van",
            payload_capacity_kg=1000,
            status="active",
        )
        db.add(vehicle)
        db.flush()

        run = DispatchRun(
            vehicle_id=vehicle.id,
            status="in_progress",
            start_latitude=23.7925,
            start_longitude=90.4078,
        )
        db.add(run)
        db.flush()

        delivery = Delivery(
            reference_code=f"TEST-{registration_number}",
            pickup_address="Gulshan, Dhaka",
            pickup_latitude=23.7925,
            pickup_longitude=90.4078,
            delivery_address="Badda, Dhaka",
            delivery_latitude=23.7808,
            delivery_longitude=90.4250,
            weight_kg=100,
            priority=3,
            status="pending",
        )
        db.add(delivery)
        db.flush()

        assignment = DeliveryAssignment(
            dispatch_run_id=run.id,
            delivery_id=delivery.id,
            status="assigned",
        )
        db.add(assignment)
        db.flush()

        pickup = RouteStop(
            dispatch_run_id=run.id,
            assignment_id=assignment.id,
            stop_type="pickup",
            sequence=1,
            address=delivery.pickup_address,
            latitude=delivery.pickup_latitude,
            longitude=delivery.pickup_longitude,
            status="pending",
        )

        delivery_stop = RouteStop(
            dispatch_run_id=run.id,
            assignment_id=assignment.id,
            stop_type="delivery",
            sequence=2,
            address=delivery.delivery_address,
            latitude=delivery.delivery_latitude,
            longitude=delivery.delivery_longitude,
            status="pending",
        )

        db.add_all([pickup, delivery_stop])

        db.add(
            OperatorVehicleAssignment(
                user_id=operator.id,
                vehicle_id=vehicle.id,
            )
        )

        db.commit()

        return {
            "run_id": run.id,
            "delivery_id": delivery.id,
            "assignment_id": assignment.id,
            "pickup_stop_id": pickup.id,
            "delivery_stop_id": delivery_stop.id,
        }


def test_unauthenticated_user_cannot_list_dispatch_runs(
    unauthenticated_client,
):
    response = unauthenticated_client.get("/api/v1/dispatch/runs")

    assert response.status_code == 401


def test_viewer_can_list_dispatch_runs(
    api_app,
    testing_session_local,
):
    with create_role_client(
        api_app,
        testing_session_local,
        "viewer",
    ) as viewer_client:
        response = viewer_client.get("/api/v1/dispatch/runs")

    assert response.status_code == 200
    assert isinstance(response.json(), list)


def test_operator_without_vehicle_assignment_sees_no_dispatch_runs(
    api_app,
    testing_session_local,
):
    with create_role_client(
        api_app,
        testing_session_local,
        "operator",
    ) as operator_client:
        response = operator_client.get("/api/v1/dispatch/runs")

    assert response.status_code == 200
    assert response.json() == []


def test_dispatcher_can_list_dispatch_runs(
    api_app,
    testing_session_local,
):
    with create_role_client(
        api_app,
        testing_session_local,
        "dispatcher",
    ) as dispatcher_client:
        response = dispatcher_client.get("/api/v1/dispatch/runs")

    assert response.status_code == 200
    assert isinstance(response.json(), list)


def test_operator_only_sees_runs_for_assigned_vehicles(
    api_app,
    testing_session_local,
):
    operator_email = "operator@routeforge.test"

    with create_role_client(
        api_app,
        testing_session_local,
        "operator",
    ) as operator_client:
        assigned_run_id = create_dispatch_run(
            testing_session_local,
            operator_email,
            "TEST-OP-001",
            assign_operator=True,
        )

        create_dispatch_run(
            testing_session_local,
            operator_email,
            "TEST-OP-002",
            assign_operator=False,
        )

        response = operator_client.get("/api/v1/dispatch/runs")

    assert response.status_code == 200

    returned_ids = {
        run["id"]
        for run in response.json()
    }

    assert returned_ids == {assigned_run_id}


def test_operator_cannot_access_another_vehicles_dispatch_run(
    api_app,
    testing_session_local,
):
    operator_email = "operator@routeforge.test"

    with create_role_client(
        api_app,
        testing_session_local,
        "operator",
    ) as operator_client:
        other_run_id = create_dispatch_run(
            testing_session_local,
            operator_email,
            "TEST-OP-003",
            assign_operator=False,
        )

        response = operator_client.get(
            f"/api/v1/dispatch/runs/{other_run_id}"
        )

    assert response.status_code == 403


def test_operator_cannot_mark_assigned_dispatch_run_ready(
    api_app,
    testing_session_local,
):
    operator_email = "operator@routeforge.test"

    with create_role_client(
        api_app,
        testing_session_local,
        "operator",
    ) as operator_client:
        run_id = create_dispatch_run(
            testing_session_local,
            operator_email,
            "TEST-OP-004",
            assign_operator=True,
        )

        response = operator_client.post(
            f"/api/v1/dispatch/runs/{run_id}/ready"
        )

    assert response.status_code == 403


def test_assigned_operator_can_execute_pickup_and_delivery(
    api_app,
    testing_session_local,
):
    operator_email = "operator@routeforge.test"

    with create_role_client(
        api_app,
        testing_session_local,
        "operator",
    ) as operator_client:
        records = create_executable_dispatch(
            testing_session_local,
            operator_email,
            "TEST-EXEC-001",
        )

        run_id = records["run_id"]
        pickup_id = records["pickup_stop_id"]
        delivery_stop_id = records["delivery_stop_id"]

        pickup_arrival = operator_client.post(
            f"/api/v1/dispatch/runs/{run_id}/stops/{pickup_id}/arrive"
        )
        assert pickup_arrival.status_code == 200

        pickup_completion = operator_client.post(
            f"/api/v1/dispatch/runs/{run_id}/stops/{pickup_id}/complete"
        )
        assert pickup_completion.status_code == 200

        with testing_session_local() as db:
            delivery = db.get(Delivery, records["delivery_id"])
            assignment = db.get(
                DeliveryAssignment,
                records["assignment_id"],
            )

            assert delivery.status == "in_transit"
            assert assignment.status == "in_progress"

        delivery_arrival = operator_client.post(
            f"/api/v1/dispatch/runs/{run_id}/stops/{delivery_stop_id}/arrive"
        )
        assert delivery_arrival.status_code == 200

        delivery_completion = operator_client.post(
            f"/api/v1/dispatch/runs/{run_id}/stops/{delivery_stop_id}/complete"
        )
        assert delivery_completion.status_code == 200

    with testing_session_local() as db:
        run = db.get(DispatchRun, records["run_id"])
        delivery = db.get(Delivery, records["delivery_id"])
        assignment = db.get(
            DeliveryAssignment,
            records["assignment_id"],
        )
        stops = list(
            db.scalars(
                select(RouteStop)
                .where(RouteStop.dispatch_run_id == records["run_id"])
                .order_by(RouteStop.sequence)
            ).all()
        )

        assert run.status == "completed"
        assert delivery.status == "delivered"
        assert assignment.status == "completed"
        assert [stop.status for stop in stops] == [
            "completed",
            "completed",
        ]


def test_operator_cannot_execute_an_unassigned_vehicle_run(
    api_app,
    testing_session_local,
):
    operator_email = "operator@routeforge.test"

    with create_role_client(
        api_app,
        testing_session_local,
        "operator",
    ) as operator_client:
        records = create_executable_dispatch(
            testing_session_local,
            operator_email,
            "TEST-EXEC-002",
        )

        with testing_session_local() as db:
            vehicle_assignment = db.scalar(
                select(OperatorVehicleAssignment).where(
                    OperatorVehicleAssignment.user_id
                    == db.scalar(
                        select(User.id).where(
                            User.email == operator_email
                        )
                    )
                )
            )
            assert vehicle_assignment is not None
            vehicle_assignment.revoked_at = __import__(
                "datetime"
            ).datetime.now(__import__("datetime").timezone.utc)
            db.commit()

        response = operator_client.post(
            f"/api/v1/dispatch/runs/{records['run_id']}/stops/"
            f"{records['pickup_stop_id']}/arrive"
        )

    assert response.status_code == 403


def test_operator_cannot_execute_stops_out_of_sequence(
    api_app,
    testing_session_local,
):
    operator_email = "operator@routeforge.test"

    with create_role_client(
        api_app,
        testing_session_local,
        "operator",
    ) as operator_client:
        records = create_executable_dispatch(
            testing_session_local,
            operator_email,
            "TEST-EXEC-003",
        )

        response = operator_client.post(
            f"/api/v1/dispatch/runs/{records['run_id']}/stops/"
            f"{records['delivery_stop_id']}/arrive"
        )

    assert response.status_code == 409


def test_operator_cannot_access_a_stop_through_another_run(
    api_app,
    testing_session_local,
):
    operator_email = "operator@routeforge.test"

    with create_role_client(
        api_app,
        testing_session_local,
        "operator",
    ) as operator_client:
        first_run = create_executable_dispatch(
            testing_session_local,
            operator_email,
            "TEST-EXEC-004",
        )

        second_run = create_executable_dispatch(
            testing_session_local,
            operator_email,
            "TEST-EXEC-005",
        )

        response = operator_client.post(
            f"/api/v1/dispatch/runs/{first_run['run_id']}/stops/"
            f"{second_run['pickup_stop_id']}/arrive"
        )

    assert response.status_code == 404
