from datetime import datetime, timedelta, timezone


def delivery_payload():
    start = datetime.now(timezone.utc) + timedelta(hours=1)
    end = start + timedelta(hours=3)

    return {
        "reference_code": "RF-DEL-0001",
        "pickup_address": "Mohammadpur, Dhaka",
        "pickup_latitude": 23.766,
        "pickup_longitude": 90.358,
        "delivery_address": "Badda, Dhaka",
        "delivery_latitude": 23.780,
        "delivery_longitude": 90.425,
        "weight_kg": 25.5,
        "priority": 3,
        "delivery_window_start": start.isoformat(),
        "delivery_window_end": end.isoformat(),
    }


def test_create_and_retrieve_delivery(client):
    response = client.post(
        "/api/v1/deliveries",
        json=delivery_payload(),
    )

    assert response.status_code == 201

    created = response.json()
    assert created["reference_code"] == "RF-DEL-0001"
    assert created["status"] == "pending"

    retrieved = client.get(
        f"/api/v1/deliveries/{created['id']}"
    )

    assert retrieved.status_code == 200
    assert retrieved.json()["id"] == created["id"]


def test_duplicate_delivery_reference_is_rejected(client):
    payload = delivery_payload()

    assert client.post("/api/v1/deliveries", json=payload).status_code == 201

    response = client.post(
        "/api/v1/deliveries",
        json=payload,
    )

    assert response.status_code == 409


def test_invalid_delivery_coordinates_are_rejected(client):
    payload = delivery_payload()
    payload["pickup_latitude"] = 91

    response = client.post(
        "/api/v1/deliveries",
        json=payload,
    )

    assert response.status_code == 422


def test_invalid_delivery_weight_is_rejected(client):
    payload = delivery_payload()
    payload["weight_kg"] = 0

    response = client.post(
        "/api/v1/deliveries",
        json=payload,
    )

    assert response.status_code == 422


def test_delivery_window_requires_valid_order(client):
    payload = delivery_payload()
    payload["delivery_window_start"], payload["delivery_window_end"] = (
        payload["delivery_window_end"],
        payload["delivery_window_start"],
    )

    response = client.post(
        "/api/v1/deliveries",
        json=payload,
    )

    assert response.status_code == 422


def test_delivery_status_transitions(client):
    created = client.post(
        "/api/v1/deliveries",
        json=delivery_payload(),
    ).json()

    delivery_id = created["id"]
    url = f"/api/v1/deliveries/{delivery_id}/status"

    started = client.patch(
        url,
        json={"status": "in_transit"},
    )

    assert started.status_code == 200
    assert started.json()["status"] == "in_transit"

    completed = client.patch(
        url,
        json={"status": "delivered"},
    )

    assert completed.status_code == 200
    assert completed.json()["status"] == "delivered"

    invalid_transition = client.patch(
        url,
        json={"status": "pending"},
    )

    assert invalid_transition.status_code == 409


def test_only_pending_deliveries_can_be_edited(client):
    created = client.post(
        "/api/v1/deliveries",
        json=delivery_payload(),
    ).json()

    delivery_id = created["id"]

    client.patch(
        f"/api/v1/deliveries/{delivery_id}/status",
        json={"status": "cancelled"},
    )

    response = client.patch(
        f"/api/v1/deliveries/{delivery_id}",
        json={"priority": 5},
    )

    assert response.status_code == 409


def test_delivery_list_filters_by_status_and_priority(client):
    client.post(
        "/api/v1/deliveries",
        json=delivery_payload(),
    )

    response = client.get(
        "/api/v1/deliveries",
        params={"status": "pending", "priority": 3},
    )

    assert response.status_code == 200
    assert len(response.json()) == 1


def test_missing_delivery_returns_404(client):
    response = client.get("/api/v1/deliveries/99999")

    assert response.status_code == 404