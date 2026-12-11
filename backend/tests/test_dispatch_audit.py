
from types import SimpleNamespace

from sqlalchemy import select

from app.api.v1.endpoints import dispatch as dispatch_endpoint
from app.models.audit_log import AuditLog


def create_vehicle(client):
    response = client.post(
        "/api/v1/fleet/vehicles",
        json={
            "registration_number": "DHAKA-AUDIT-001",
            "vehicle_type": "van",
            "payload_capacity_kg": 500,
            "status": "active",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def create_delivery(client):
    response = client.post(
        "/api/v1/deliveries",
        json={
            "reference_code": "DEL-AUDIT-001",
            "pickup_address": "Gulshan, Dhaka",
            "pickup_latitude": 23.7925,
            "pickup_longitude": 90.4078,
            "delivery_address": "Badda, Dhaka",
            "delivery_latitude": 23.7806,
            "delivery_longitude": 90.4250,
            "weight_kg": 100,
            "priority": 3,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_dispatch_lifecycle_writes_audit_events_atomically(
    client,
    monkeypatch,
    operator_client_factory,
    testing_session_local,
    test_admin,
):
    vehicle = create_vehicle(client)
    delivery = create_delivery(client)

    run_response = client.post(
        "/api/v1/dispatch/runs",
        json={
            "vehicle_id": vehicle["id"],
            "start_latitude": 23.7925,
            "start_longitude": 90.4078,
        },
    )
    assert run_response.status_code == 201, run_response.text
    run = run_response.json()

    assignment_response = client.post(
        f"/api/v1/dispatch/runs/{run['id']}/assignments",
        json={"delivery_id": delivery["id"]},
    )
    assert assignment_response.status_code == 201, assignment_response.text
    assignment = assignment_response.json()

    fake_result = SimpleNamespace(
        algorithm="nearest_feasible_neighbor",
        total_distance_m=2500.0,
        stops=(
            SimpleNamespace(
                delivery_id=delivery["id"],
                stop_type="pickup",
                sequence=1,
            ),
            SimpleNamespace(
                delivery_id=delivery["id"],
                stop_type="delivery",
                sequence=2,
            ),
        ),
    )

    monkeypatch.setattr(
        dispatch_endpoint,
        "load_road_graph",
        lambda: object(),
    )
    monkeypatch.setattr(
        dispatch_endpoint,
        "load_operating_boundary",
        lambda: object(),
    )
    monkeypatch.setattr(
        dispatch_endpoint,
        "optimize_delivery_route",
        lambda *args, **kwargs: fake_result,
    )

    optimize_response = client.post(
        f"/api/v1/dispatch/runs/{run['id']}/optimize"
    )
    assert optimize_response.status_code == 200, optimize_response.text
    optimized = optimize_response.json()

    stops = {
        stop["stop_type"]: stop
        for stop in optimized["stops"]
        if stop["assignment_id"] == assignment["id"]
    }
    pickup = stops["pickup"]
    delivery_stop = stops["delivery"]

    ready_response = client.post(
        f"/api/v1/dispatch/runs/{run['id']}/ready"
    )
    assert ready_response.status_code == 200, ready_response.text

    start_response = client.post(
        f"/api/v1/dispatch/runs/{run['id']}/start"
    )
    assert start_response.status_code == 200, start_response.text

    with operator_client_factory(vehicle["id"], run["id"]) as operator_client:
        arrival = operator_client.post(
            f"/api/v1/dispatch/runs/{run['id']}/stops/{pickup['id']}/arrive"
        )
        assert arrival.status_code == 200, arrival.text

        completion = operator_client.post(
            f"/api/v1/dispatch/runs/{run['id']}/stops/{pickup['id']}/complete"
        )
        assert completion.status_code == 200, completion.text

        arrival = operator_client.post(
            f"/api/v1/dispatch/runs/{run['id']}/stops/{delivery_stop['id']}/arrive"
        )
        assert arrival.status_code == 200, arrival.text

        completion = operator_client.post(
            f"/api/v1/dispatch/runs/{run['id']}/stops/{delivery_stop['id']}/complete"
        )
        assert completion.status_code == 200, completion.text
        assert completion.json()["status"] == "completed"

    with testing_session_local() as db:
        events = list(
            db.scalars(
                select(AuditLog)
                .where(
                    AuditLog.action.in_(
                        [
                            "dispatch_run.created",
                            "delivery.assigned",
                            "dispatch_run.optimized",
                            "dispatch_run.ready",
                            "dispatch_run.started",
                            "route_stop.arrived",
                            "route_stop.completed",
                            "dispatch_run.completed",
                        ]
                    )
                )
                .order_by(AuditLog.id)
            ).all()
        )

    actions = [event.action for event in events]

    assert actions == [
        "dispatch_run.created",
        "delivery.assigned",
        "dispatch_run.optimized",
        "dispatch_run.ready",
        "dispatch_run.started",
        "route_stop.arrived",
        "route_stop.completed",
        "route_stop.arrived",
        "route_stop.completed",
        "dispatch_run.completed",
    ]

    admin_actions = {
        "dispatch_run.created",
        "delivery.assigned",
        "dispatch_run.optimized",
        "dispatch_run.ready",
        "dispatch_run.started",
    }

    for event in events:
        assert event.actor_user_id is not None
        assert event.request_id is None

        if event.action in admin_actions:
            assert event.actor_user_id == test_admin.id
            assert event.actor_role == "admin"
        else:
            assert event.actor_role == "operator"

    assert events[0].details == {
        "vehicle_id": vehicle["id"],
        "status": "draft",
    }

    assert events[1].details == {
        "dispatch_run_id": run["id"],
        "delivery_id": delivery["id"],
        "vehicle_id": vehicle["id"],
        "status": "assigned",
    }

    assert events[2].details["algorithm"] == "nearest_feasible_neighbor"
    assert events[2].details["total_distance_m"] == 2500.0
    assert events[2].details["active_assignment_count"] == 1
    assert events[2].details["stop_count"] == 2

    assert events[5].details["stop_type"] == "pickup"
    assert events[6].details["stop_type"] == "pickup"
    assert events[6].details["previous_delivery_status"] == "pending"
    assert events[6].details["delivery_status"] == "in_transit"

    assert events[7].details["stop_type"] == "delivery"
    assert events[8].details["stop_type"] == "delivery"
    assert events[9].details["status"] == "completed"

    for event in events:
        assert "pickup_address" not in (event.details or {})
        assert "delivery_address" not in (event.details or {})
