
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.models.audit_log import AuditLog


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


def test_delivery_api_writes_audit_events_atomically(
    client,
    testing_session_local,
    test_admin,
):
    created_response = client.post(
        "/api/v1/deliveries",
        json=delivery_payload(),
    )

    assert created_response.status_code == 201
    delivery_id = created_response.json()["id"]

    updated_response = client.patch(
        f"/api/v1/deliveries/{delivery_id}",
        json={"priority": 5},
    )

    assert updated_response.status_code == 200
    assert updated_response.json()["priority"] == 5

    started_response = client.patch(
        f"/api/v1/deliveries/{delivery_id}/status",
        json={"status": "in_transit"},
    )

    assert started_response.status_code == 200

    completed_response = client.patch(
        f"/api/v1/deliveries/{delivery_id}/status",
        json={"status": "delivered"},
    )

    assert completed_response.status_code == 200

    invalid_response = client.patch(
        f"/api/v1/deliveries/{delivery_id}/status",
        json={"status": "pending"},
    )

    assert invalid_response.status_code == 409

    with testing_session_local() as db:
        events = list(
            db.scalars(
                select(AuditLog)
                .where(
                    AuditLog.resource_type == "delivery",
                    AuditLog.resource_id == str(delivery_id),
                )
                .order_by(AuditLog.id)
            ).all()
        )

    assert [event.action for event in events] == [
        "delivery.created",
        "delivery.updated",
        "delivery.status_changed",
        "delivery.status_changed",
    ]

    assert all(
        event.actor_user_id == test_admin.id
        for event in events
    )

    assert all(event.actor_role == "admin" for event in events)

    assert events[0].details == {
        "status": "pending",
        "priority": 3,
    }

    assert events[1].details == {
        "changed_fields": ["priority"],
    }

    assert events[2].details == {
        "previous_status": "pending",
        "new_status": "in_transit",
    }

    assert events[3].details == {
        "previous_status": "in_transit",
        "new_status": "delivered",
    }

    # The rejected transition must not create an audit event.
    assert len(events) == 4
