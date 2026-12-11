
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.api.v1.endpoints import dispatch as dispatch_endpoint
from app.core.security import create_access_token, get_password_hash
from app.models.user import User


def create_vehicle(client, **overrides):
    payload = {
        "registration_number": "DHAKA-TEST-001",
        "vehicle_type": "van",
        "payload_capacity_kg": 500,
        "status": "active",
    }
    payload.update(overrides)

    response = client.post("/api/v1/fleet/vehicles", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def create_delivery(client, **overrides):
    payload = {
        "reference_code": "DEL-TEST-001",
        "pickup_address": "Gulshan, Dhaka",
        "pickup_latitude": 23.7925,
        "pickup_longitude": 90.4078,
        "delivery_address": "Badda, Dhaka",
        "delivery_latitude": 23.7806,
        "delivery_longitude": 90.4250,
        "weight_kg": 100,
        "priority": 3,
    }
    payload.update(overrides)

    response = client.post("/api/v1/deliveries", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def create_dispatch_run(client, vehicle_id):
    response = client.post(
        "/api/v1/dispatch/runs",
        json={
            "vehicle_id": vehicle_id,
            "start_latitude": 23.7925,
            "start_longitude": 90.4078,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def assign_delivery(client, run_id, delivery_id):
    response = client.post(
        f"/api/v1/dispatch/runs/{run_id}/assignments",
        json={"delivery_id": delivery_id},
    )
    assert response.status_code == 201, response.text
    return response.json()


def install_fake_route_dependencies(monkeypatch, optimizer):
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
        optimizer,
    )


def fake_optimization_result(delivery_id):
    return SimpleNamespace(
        algorithm="nearest_feasible_neighbor",
        total_distance_m=2500.0,
        stops=(
            SimpleNamespace(
                delivery_id=delivery_id,
                stop_type="pickup",
                sequence=1,
            ),
            SimpleNamespace(
                delivery_id=delivery_id,
                stop_type="delivery",
                sequence=2,
            ),
        ),
    )


def fake_multi_delivery_result(delivery_ids):
    stops = []
    sequence = 1

    for delivery_id in delivery_ids:
        stops.append(
            SimpleNamespace(
                delivery_id=delivery_id,
                stop_type="pickup",
                sequence=sequence,
            )
        )
        sequence += 1

        stops.append(
            SimpleNamespace(
                delivery_id=delivery_id,
                stop_type="delivery",
                sequence=sequence,
            )
        )
        sequence += 1

    return SimpleNamespace(
        algorithm="nearest_feasible_neighbor",
        total_distance_m=3500.0,
        stops=tuple(stops),
    )


def optimize_run(client, monkeypatch, run_id, delivery_ids):
    result = fake_multi_delivery_result(delivery_ids)

    install_fake_route_dependencies(
        monkeypatch,
        lambda *args, **kwargs: result,
    )

    response = client.post(
        f"/api/v1/dispatch/runs/{run_id}/optimize"
    )

    assert response.status_code == 200, response.text
    return response.json()


def get_stop(detail, assignment_id, stop_type):
    matches = [
        stop
        for stop in detail["stops"]
        if stop["assignment_id"] == assignment_id
        and stop["stop_type"] == stop_type
    ]

    assert len(matches) == 1
    return matches[0]


def arrive_at_stop(client, run_id, stop_id):
    return client.post(
        f"/api/v1/dispatch/runs/{run_id}/stops/{stop_id}/arrive"
    )


def complete_stop(client, run_id, stop_id):
    return client.post(
        f"/api/v1/dispatch/runs/{run_id}/stops/{stop_id}/complete"
    )


def create_role_client(
    api_app,
    testing_session_local,
    role,
    email,
):
    """Create an authenticated test client for a specific role."""

    with testing_session_local() as db:
        user = User(
            email=email,
            full_name=f"RouteForge Test {role.title()}",
            password_hash=get_password_hash(
                "RouteForgeTestAccount123!"
            ),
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


def test_create_dispatch_run(client):
    vehicle = create_vehicle(client)

    response = client.post(
        "/api/v1/dispatch/runs",
        json={
            "vehicle_id": vehicle["id"],
            "start_latitude": 23.7925,
            "start_longitude": 90.4078,
        },
    )

    assert response.status_code == 201
    assert response.json()["status"] == "draft"
    assert response.json()["vehicle_id"] == vehicle["id"]


def test_dispatch_run_rejects_missing_vehicle(client):
    response = client.post(
        "/api/v1/dispatch/runs",
        json={
            "vehicle_id": 999,
            "start_latitude": 23.7925,
            "start_longitude": 90.4078,
        },
    )

    assert response.status_code == 404


def test_dispatch_run_rejects_inactive_vehicle(client):
    vehicle = create_vehicle(client, status="maintenance")

    response = client.post(
        "/api/v1/dispatch/runs",
        json={
            "vehicle_id": vehicle["id"],
            "start_latitude": 23.7925,
            "start_longitude": 90.4078,
        },
    )

    assert response.status_code == 409


def test_vehicle_cannot_have_two_nonterminal_dispatch_runs(client):
    vehicle = create_vehicle(client)

    create_dispatch_run(client, vehicle["id"])

    response = client.post(
        "/api/v1/dispatch/runs",
        json={
            "vehicle_id": vehicle["id"],
            "start_latitude": 23.7925,
            "start_longitude": 90.4078,
        },
    )

    assert response.status_code == 409


def test_assign_delivery_creates_pickup_and_delivery_stops(client):
    vehicle = create_vehicle(client)
    delivery = create_delivery(client)
    run = create_dispatch_run(client, vehicle["id"])

    assignment = assign_delivery(client, run["id"], delivery["id"])

    detail = client.get(f"/api/v1/dispatch/runs/{run['id']}")

    assert detail.status_code == 200
    data = detail.json()

    assert len(data["assignments"]) == 1
    assert len(data["stops"]) == 2

    stops = {stop["stop_type"]: stop for stop in data["stops"]}

    assert set(stops) == {"pickup", "delivery"}
    assert stops["pickup"]["assignment_id"] == assignment["id"]
    assert stops["delivery"]["assignment_id"] == assignment["id"]
    assert stops["pickup"]["sequence"] is None
    assert stops["delivery"]["sequence"] is None


def test_assignment_rejects_delivery_above_vehicle_capacity(client):
    vehicle = create_vehicle(client, payload_capacity_kg=50)
    delivery = create_delivery(client, weight_kg=100)
    run = create_dispatch_run(client, vehicle["id"])

    response = client.post(
        f"/api/v1/dispatch/runs/{run['id']}/assignments",
        json={"delivery_id": delivery["id"]},
    )

    assert response.status_code == 422

    detail = client.get(f"/api/v1/dispatch/runs/{run['id']}").json()
    assert detail["assignments"] == []
    assert detail["stops"] == []


def test_delivery_cannot_have_two_active_assignments(client):
    vehicle_one = create_vehicle(client)
    vehicle_two = create_vehicle(
        client,
        registration_number="DHAKA-TEST-002",
    )
    delivery = create_delivery(client)

    run_one = create_dispatch_run(client, vehicle_one["id"])
    run_two = create_dispatch_run(client, vehicle_two["id"])

    first = client.post(
        f"/api/v1/dispatch/runs/{run_one['id']}/assignments",
        json={"delivery_id": delivery["id"]},
    )
    assert first.status_code == 201

    second = client.post(
        f"/api/v1/dispatch/runs/{run_two['id']}/assignments",
        json={"delivery_id": delivery["id"]},
    )

    assert second.status_code == 409


def test_cancel_assignment_cancels_its_stops(client):
    vehicle = create_vehicle(client)
    delivery = create_delivery(client)
    run = create_dispatch_run(client, vehicle["id"])

    assignment = assign_delivery(client, run["id"], delivery["id"])

    response = client.delete(
        f"/api/v1/dispatch/runs/{run['id']}/assignments/{assignment['id']}"
    )

    assert response.status_code == 200
    assert response.json()["status"] == "cancelled"

    detail = client.get(f"/api/v1/dispatch/runs/{run['id']}").json()

    assert len(detail["stops"]) == 2
    assert all(stop["status"] == "cancelled" for stop in detail["stops"])


def test_assignment_rejects_non_pending_delivery(client):
    vehicle = create_vehicle(client)
    delivery = create_delivery(client)

    status_response = client.patch(
        f"/api/v1/deliveries/{delivery['id']}/status",
        json={"status": "cancelled"},
    )
    assert status_response.status_code == 200

    run = create_dispatch_run(client, vehicle["id"])

    response = client.post(
        f"/api/v1/dispatch/runs/{run['id']}/assignments",
        json={"delivery_id": delivery["id"]},
    )

    assert response.status_code == 409


def test_assignment_rejects_nonexistent_delivery(client):
    vehicle = create_vehicle(client)
    run = create_dispatch_run(client, vehicle["id"])

    response = client.post(
        f"/api/v1/dispatch/runs/{run['id']}/assignments",
        json={"delivery_id": 999},
    )

    assert response.status_code == 404


def test_dispatch_run_list_supports_status_filter(client):
    vehicle = create_vehicle(client)
    run = create_dispatch_run(client, vehicle["id"])

    response = client.get(
        "/api/v1/dispatch/runs",
        params={"status": "draft"},
    )

    assert response.status_code == 200
    assert any(item["id"] == run["id"] for item in response.json())


def test_dispatch_run_detail_returns_404_for_unknown_run(client):
    response = client.get("/api/v1/dispatch/runs/999")

    assert response.status_code == 404


def test_optimize_dispatch_run_persists_route(client, monkeypatch):
    vehicle = create_vehicle(client)
    delivery = create_delivery(client)
    run = create_dispatch_run(client, vehicle["id"])
    assign_delivery(client, run["id"], delivery["id"])

    expected_result = fake_optimization_result(delivery["id"])
    optimizer_calls = []

    def fake_optimizer(*args, **kwargs):
        optimizer_calls.append((args, kwargs))
        return expected_result

    install_fake_route_dependencies(monkeypatch, fake_optimizer)

    response = client.post(
        f"/api/v1/dispatch/runs/{run['id']}/optimize"
    )

    assert response.status_code == 200, response.text
    data = response.json()

    assert len(optimizer_calls) == 1
    assert data["status"] == "optimized"
    assert data["optimization_algorithm"] == "nearest_feasible_neighbor"
    assert data["total_distance_m"] == 2500.0
    assert data["optimized_at"] is not None

    assert len(data["stops"]) == 2

    stops = sorted(data["stops"], key=lambda stop: stop["sequence"])

    assert [stop["stop_type"] for stop in stops] == [
        "pickup",
        "delivery",
    ]
    assert [stop["sequence"] for stop in stops] == [1, 2]
    assert all(stop["status"] == "pending" for stop in stops)


def test_optimized_dispatch_run_cannot_be_optimized_again(
    client,
    monkeypatch,
):
    vehicle = create_vehicle(client)
    delivery = create_delivery(client)
    run = create_dispatch_run(client, vehicle["id"])
    assign_delivery(client, run["id"], delivery["id"])

    optimizer_calls = []

    def fake_optimizer(*args, **kwargs):
        optimizer_calls.append(True)
        return fake_optimization_result(delivery["id"])

    install_fake_route_dependencies(monkeypatch, fake_optimizer)

    first_response = client.post(
        f"/api/v1/dispatch/runs/{run['id']}/optimize"
    )
    assert first_response.status_code == 200, first_response.text

    second_response = client.post(
        f"/api/v1/dispatch/runs/{run['id']}/optimize"
    )

    assert second_response.status_code == 409
    assert len(optimizer_calls) == 1


def test_optimization_failure_rolls_back_dispatch_run(
    client,
    monkeypatch,
):
    vehicle = create_vehicle(client)
    delivery = create_delivery(client)
    run = create_dispatch_run(client, vehicle["id"])
    assign_delivery(client, run["id"], delivery["id"])

    def failing_optimizer(*args, **kwargs):
        raise ValueError("No feasible route exists")

    install_fake_route_dependencies(monkeypatch, failing_optimizer)

    response = client.post(
        f"/api/v1/dispatch/runs/{run['id']}/optimize"
    )

    assert response.status_code == 422

    detail_response = client.get(
        f"/api/v1/dispatch/runs/{run['id']}"
    )

    assert detail_response.status_code == 200
    data = detail_response.json()

    assert data["status"] == "draft"
    assert data["total_distance_m"] is None
    assert data["optimization_algorithm"] is None
    assert data["optimized_at"] is None
    assert all(stop["sequence"] is None for stop in data["stops"])


def test_optimization_returns_service_unavailable_when_graph_is_missing(
    client,
    monkeypatch,
):
    vehicle = create_vehicle(client)
    delivery = create_delivery(client)
    run = create_dispatch_run(client, vehicle["id"])
    assign_delivery(client, run["id"], delivery["id"])

    def missing_graph():
        raise FileNotFoundError("Dhaka road graph not found")

    monkeypatch.setattr(
        dispatch_endpoint,
        "load_road_graph",
        missing_graph,
    )
    monkeypatch.setattr(
        dispatch_endpoint,
        "load_operating_boundary",
        lambda: object(),
    )

    response = client.post(
        f"/api/v1/dispatch/runs/{run['id']}/optimize"
    )

    assert response.status_code == 503

    detail = client.get(
        f"/api/v1/dispatch/runs/{run['id']}"
    ).json()

    assert detail["status"] == "draft"
    assert all(stop["sequence"] is None for stop in detail["stops"])


# ---------------------------------------------------------------------------
# Route execution and delivery lifecycle tests
# ---------------------------------------------------------------------------


def test_dispatch_run_full_execution_lifecycle(
    client,
    monkeypatch,
    operator_client_factory,
):
    vehicle = create_vehicle(client)
    delivery = create_delivery(client)
    run = create_dispatch_run(client, vehicle["id"])
    assignment = assign_delivery(client, run["id"], delivery["id"])

    with operator_client_factory(vehicle["id"], run["id"]) as operator_client:
        optimized = optimize_run(
            client,
            monkeypatch,
            run["id"],
            [delivery["id"]],
        )

        assert optimized["status"] == "optimized"

        pickup = get_stop(optimized, assignment["id"], "pickup")
        delivery_stop = get_stop(optimized, assignment["id"], "delivery")

        ready_response = client.post(
            f"/api/v1/dispatch/runs/{run['id']}/ready"
        )

        assert ready_response.status_code == 200, ready_response.text
        assert ready_response.json()["status"] == "ready"

        start_response = client.post(
            f"/api/v1/dispatch/runs/{run['id']}/start"
        )

        assert start_response.status_code == 200, start_response.text
        assert start_response.json()["status"] == "in_progress"

        pickup_arrival = arrive_at_stop(
            operator_client,
            run["id"],
            pickup["id"],
        )

        assert pickup_arrival.status_code == 200, pickup_arrival.text
        assert get_stop(
            pickup_arrival.json(),
            assignment["id"],
            "pickup",
        )["status"] == "arrived"

        pickup_completion = complete_stop(
            operator_client,
            run["id"],
            pickup["id"],
        )

        assert pickup_completion.status_code == 200, pickup_completion.text
        pickup_data = pickup_completion.json()

        assert get_stop(
            pickup_data,
            assignment["id"],
            "pickup",
        )["status"] == "completed"
        assert pickup_data["assignments"][0]["status"] == "in_progress"

        delivery_response = client.get(
            f"/api/v1/deliveries/{delivery['id']}"
        )

        assert delivery_response.status_code == 200
        assert delivery_response.json()["status"] == "in_transit"

        delivery_arrival = arrive_at_stop(
            operator_client,
            run["id"],
            delivery_stop["id"],
        )

        assert delivery_arrival.status_code == 200, delivery_arrival.text

        delivery_completion = complete_stop(
            operator_client,
            run["id"],
            delivery_stop["id"],
        )

        assert delivery_completion.status_code == 200, delivery_completion.text
        completed_data = delivery_completion.json()

        assert completed_data["status"] == "completed"
        assert completed_data["assignments"][0]["status"] == "completed"

        assert get_stop(
            completed_data,
            assignment["id"],
            "delivery",
        )["status"] == "completed"

        delivery_response = client.get(
            f"/api/v1/deliveries/{delivery['id']}"
        )

        assert delivery_response.status_code == 200
        assert delivery_response.json()["status"] == "delivered"


def test_dispatch_execution_rejects_out_of_order_stop(
    client,
    monkeypatch,
    operator_client_factory,
):
    vehicle = create_vehicle(client)
    delivery = create_delivery(client)
    run = create_dispatch_run(client, vehicle["id"])
    assignment = assign_delivery(client, run["id"], delivery["id"])

    with operator_client_factory(vehicle["id"], run["id"]) as operator_client:
        optimized = optimize_run(
            client,
            monkeypatch,
            run["id"],
            [delivery["id"]],
        )

        pickup = get_stop(optimized, assignment["id"], "pickup")
        delivery_stop = get_stop(optimized, assignment["id"], "delivery")

        ready_response = client.post(
            f"/api/v1/dispatch/runs/{run['id']}/ready"
        )
        assert ready_response.status_code == 200

        start_response = client.post(
            f"/api/v1/dispatch/runs/{run['id']}/start"
        )
        assert start_response.status_code == 200

        response = arrive_at_stop(
            operator_client,
            run["id"],
            delivery_stop["id"],
        )

        assert response.status_code == 409

        response = arrive_at_stop(
            operator_client,
            run["id"],
            pickup["id"],
        )

        assert response.status_code == 200, response.text


def test_dispatch_stop_cannot_be_completed_before_arrival(
    client,
    monkeypatch,
    operator_client_factory,
):
    vehicle = create_vehicle(client)
    delivery = create_delivery(client)
    run = create_dispatch_run(client, vehicle["id"])
    assignment = assign_delivery(client, run["id"], delivery["id"])

    with operator_client_factory(vehicle["id"], run["id"]) as operator_client:
        optimized = optimize_run(
            client,
            monkeypatch,
            run["id"],
            [delivery["id"]],
        )

        pickup = get_stop(optimized, assignment["id"], "pickup")

        assert client.post(
            f"/api/v1/dispatch/runs/{run['id']}/ready"
        ).status_code == 200

        assert client.post(
            f"/api/v1/dispatch/runs/{run['id']}/start"
        ).status_code == 200

        response = complete_stop(
            operator_client,
            run["id"],
            pickup["id"],
        )

        assert response.status_code == 409


def test_dispatch_run_with_cancelled_assignment_can_execute(
    client,
    monkeypatch,
    operator_client_factory,
):
    vehicle = create_vehicle(client)

    active_delivery = create_delivery(
        client,
        reference_code="DEL-ACTIVE-001",
    )
    cancelled_delivery = create_delivery(
        client,
        reference_code="DEL-CANCELLED-001",
    )

    run = create_dispatch_run(client, vehicle["id"])

    active_assignment = assign_delivery(
        client,
        run["id"],
        active_delivery["id"],
    )
    cancelled_assignment = assign_delivery(
        client,
        run["id"],
        cancelled_delivery["id"],
    )

    cancel_response = client.delete(
        f"/api/v1/dispatch/runs/{run['id']}/assignments/"
        f"{cancelled_assignment['id']}"
    )

    assert cancel_response.status_code == 200
    assert cancel_response.json()["status"] == "cancelled"

    with operator_client_factory(vehicle["id"], run["id"]) as operator_client:
        optimized = optimize_run(
            client,
            monkeypatch,
            run["id"],
            [active_delivery["id"]],
        )

        assert optimized["status"] == "optimized"

        assert len(optimized["assignments"]) == 2
        assert len(optimized["stops"]) == 4

        cancelled_stops = [
            stop
            for stop in optimized["stops"]
            if stop["assignment_id"] == cancelled_assignment["id"]
        ]

        assert len(cancelled_stops) == 2
        assert all(
            stop["status"] == "cancelled"
            for stop in cancelled_stops
        )

        active_pickup = get_stop(
            optimized,
            active_assignment["id"],
            "pickup",
        )
        active_delivery_stop = get_stop(
            optimized,
            active_assignment["id"],
            "delivery",
        )

        assert active_pickup["sequence"] == 1
        assert active_delivery_stop["sequence"] == 2

        ready_response = client.post(
            f"/api/v1/dispatch/runs/{run['id']}/ready"
        )

        assert ready_response.status_code == 200, ready_response.text
        assert ready_response.json()["status"] == "ready"

        start_response = client.post(
            f"/api/v1/dispatch/runs/{run['id']}/start"
        )

        assert start_response.status_code == 200, start_response.text

        assert arrive_at_stop(
            operator_client,
            run["id"],
            active_pickup["id"],
        ).status_code == 200

        pickup_completion = complete_stop(
            operator_client,
            run["id"],
            active_pickup["id"],
        )

        assert pickup_completion.status_code == 200, pickup_completion.text

        assert arrive_at_stop(
            operator_client,
            run["id"],
            active_delivery_stop["id"],
        ).status_code == 200

        delivery_completion = complete_stop(
            operator_client,
            run["id"],
            active_delivery_stop["id"],
        )

        assert delivery_completion.status_code == 200, delivery_completion.text

        completed_data = delivery_completion.json()

        assert completed_data["status"] == "completed"

        assignment_statuses = {
            item["id"]: item["status"]
            for item in completed_data["assignments"]
        }

        assert assignment_statuses[active_assignment["id"]] == "completed"
        assert assignment_statuses[cancelled_assignment["id"]] == "cancelled"

        final_cancelled_stops = [
            stop
            for stop in completed_data["stops"]
            if stop["assignment_id"] == cancelled_assignment["id"]
        ]

        assert len(final_cancelled_stops) == 2
        assert all(
            stop["status"] == "cancelled"
            for stop in final_cancelled_stops
        )


# ---------------------------------------------------------------------------
# Dispatch execution authorization tests
# ---------------------------------------------------------------------------


def test_admin_and_dispatcher_cannot_execute_route_stops(
    client,
    api_app,
    testing_session_local,
):
    vehicle = create_vehicle(client)
    delivery = create_delivery(client)
    run = create_dispatch_run(client, vehicle["id"])
    assignment = assign_delivery(client, run["id"], delivery["id"])

    detail = client.get(
        f"/api/v1/dispatch/runs/{run['id']}"
    )
    assert detail.status_code == 200

    pickup = get_stop(detail.json(), assignment["id"], "pickup")

    admin_arrival = arrive_at_stop(client, run["id"], pickup["id"])
    assert admin_arrival.status_code == 403, admin_arrival.text

    admin_completion = complete_stop(client, run["id"], pickup["id"])
    assert admin_completion.status_code == 403, admin_completion.text

    with create_role_client(
        api_app,
        testing_session_local,
        role="dispatcher",
        email="dispatcher-execution-test@routeforge.test",
    ) as dispatcher_client:
        dispatcher_arrival = arrive_at_stop(
            dispatcher_client,
            run["id"],
            pickup["id"],
        )
        assert dispatcher_arrival.status_code == 403, dispatcher_arrival.text

        dispatcher_completion = complete_stop(
            dispatcher_client,
            run["id"],
            pickup["id"],
        )
        assert dispatcher_completion.status_code == 403, dispatcher_completion.text


def test_unassigned_operator_cannot_execute_route_stops(
    client,
    api_app,
    testing_session_local,
):
    vehicle = create_vehicle(client)
    delivery = create_delivery(client)
    run = create_dispatch_run(client, vehicle["id"])
    assignment = assign_delivery(client, run["id"], delivery["id"])

    detail = client.get(
        f"/api/v1/dispatch/runs/{run['id']}"
    )
    assert detail.status_code == 200

    pickup = get_stop(detail.json(), assignment["id"], "pickup")

    with create_role_client(
        api_app,
        testing_session_local,
        role="operator",
        email="unassigned-operator-test@routeforge.test",
    ) as operator_client:
        arrival = arrive_at_stop(
            operator_client,
            run["id"],
            pickup["id"],
        )
        assert arrival.status_code == 403, arrival.text

        completion = complete_stop(
            operator_client,
            run["id"],
            pickup["id"],
        )
        assert completion.status_code == 403, completion.text


def test_operator_can_only_list_runs_for_assigned_vehicles(
    client,
    operator_client_factory,
):
    assigned_vehicle = create_vehicle(client)
    other_vehicle = create_vehicle(
        client,
        registration_number="DHAKA-TEST-002",
    )

    assigned_run = create_dispatch_run(client, assigned_vehicle["id"])
    other_run = create_dispatch_run(client, other_vehicle["id"])

    with operator_client_factory(
        assigned_vehicle["id"],
        assigned_run["id"],
    ) as operator_client:
        response = operator_client.get("/api/v1/dispatch/runs")

        assert response.status_code == 200, response.text

        returned_ids = {
            item["id"]
            for item in response.json()
        }

        assert assigned_run["id"] in returned_ids
        assert other_run["id"] not in returned_ids

        # Supplying another vehicle's ID must not bypass the assignment filter.
        filtered_response = operator_client.get(
            "/api/v1/dispatch/runs",
            params={"vehicle_id": other_vehicle["id"]},
        )

        assert filtered_response.status_code == 200
        assert filtered_response.json() == []


def test_operator_cannot_read_dispatch_run_for_unassigned_vehicle(
    client,
    operator_client_factory,
):
    assigned_vehicle = create_vehicle(client)
    other_vehicle = create_vehicle(
        client,
        registration_number="DHAKA-TEST-002",
    )

    assigned_run = create_dispatch_run(client, assigned_vehicle["id"])
    other_run = create_dispatch_run(client, other_vehicle["id"])

    with operator_client_factory(
        assigned_vehicle["id"],
        assigned_run["id"],
    ) as operator_client:
        own_run_response = operator_client.get(
            f"/api/v1/dispatch/runs/{assigned_run['id']}"
        )

        assert own_run_response.status_code == 200, own_run_response.text

        other_run_response = operator_client.get(
            f"/api/v1/dispatch/runs/{other_run['id']}"
        )

        assert other_run_response.status_code == 403, other_run_response.text
