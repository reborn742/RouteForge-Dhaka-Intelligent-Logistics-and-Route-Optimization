def vehicle_payload():
    return {
        "registration_number": "DHAKA-METRO-1234",
        "vehicle_type": "van",
        "payload_capacity_kg": 1200,
    }


def test_create_and_retrieve_vehicle(client):
    response = client.post(
        "/api/v1/fleet/vehicles",
        json=vehicle_payload(),
    )

    assert response.status_code == 201

    created = response.json()
    assert created["registration_number"] == "DHAKA-METRO-1234"
    assert created["status"] == "active"

    retrieved = client.get(
        f"/api/v1/fleet/vehicles/{created['id']}"
    )

    assert retrieved.status_code == 200
    assert retrieved.json()["id"] == created["id"]


def test_duplicate_registration_is_rejected(client):
    payload = vehicle_payload()

    assert client.post("/api/v1/fleet/vehicles", json=payload).status_code == 201

    response = client.post(
        "/api/v1/fleet/vehicles",
        json=payload,
    )

    assert response.status_code == 409


def test_vehicle_registration_is_normalized(client):
    payload = vehicle_payload()
    payload["registration_number"] = "  dhaka-metro-1234  "

    response = client.post(
        "/api/v1/fleet/vehicles",
        json=payload,
    )

    assert response.status_code == 201
    assert response.json()["registration_number"] == "DHAKA-METRO-1234"


def test_invalid_vehicle_capacity_is_rejected(client):
    payload = vehicle_payload()
    payload["payload_capacity_kg"] = 0

    response = client.post(
        "/api/v1/fleet/vehicles",
        json=payload,
    )

    assert response.status_code == 422


def test_vehicle_update_and_filter(client):
    created = client.post(
        "/api/v1/fleet/vehicles",
        json=vehicle_payload(),
    ).json()

    updated = client.patch(
        f"/api/v1/fleet/vehicles/{created['id']}",
        json={"status": "maintenance"},
    )

    assert updated.status_code == 200
    assert updated.json()["status"] == "maintenance"

    filtered = client.get(
        "/api/v1/fleet/vehicles",
        params={"status": "maintenance"},
    )

    assert filtered.status_code == 200
    assert len(filtered.json()) == 1
    assert filtered.json()[0]["id"] == created["id"]


def test_missing_vehicle_returns_404(client):
    response = client.get("/api/v1/fleet/vehicles/99999")

    assert response.status_code == 404


def test_vehicle_patch_rejects_null_values(client):
    created = client.post(
        "/api/v1/fleet/vehicles",
        json=vehicle_payload(),
    ).json()

    response = client.patch(
        f"/api/v1/fleet/vehicles/{created['id']}",
        json={"vehicle_type": None},
    )

    assert response.status_code == 422