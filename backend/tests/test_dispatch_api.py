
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

    response = client.post(
        f"/api/v1/dispatch/runs/{run['id']}/assignments",
        json={"delivery_id": delivery["id"]},
    )

    assert response.status_code == 201
    assignment = response.json()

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

    assignment_response = client.post(
        f"/api/v1/dispatch/runs/{run['id']}/assignments",
        json={"delivery_id": delivery["id"]},
    )
    assignment_id = assignment_response.json()["id"]

    response = client.delete(
        f"/api/v1/dispatch/runs/{run['id']}/assignments/{assignment_id}"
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
