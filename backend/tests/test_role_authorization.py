
import logging
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import Request
from fastapi.testclient import TestClient

from app.core.security import create_access_token, get_password_hash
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


def vehicle_payload(registration_number="AUTH-TEST-001"):
    return {
        "registration_number": registration_number,
        "vehicle_type": "van",
        "payload_capacity_kg": 1200,
    }


def delivery_payload(reference_code="RF-AUTH-TEST-001"):
    start = datetime.now(timezone.utc) + timedelta(hours=1)
    end = start + timedelta(hours=3)

    return {
        "reference_code": reference_code,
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


def test_viewer_can_read_fleet_and_delivery_records(
    api_app,
    testing_session_local,
    client,
):
    vehicle = client.post(
        "/api/v1/fleet/vehicles",
        json=vehicle_payload(),
    )
    assert vehicle.status_code == 201
    vehicle_id = vehicle.json()["id"]

    delivery = client.post(
        "/api/v1/deliveries",
        json=delivery_payload(),
    )
    assert delivery.status_code == 201
    delivery_id = delivery.json()["id"]

    with create_role_client(
        api_app,
        testing_session_local,
        "viewer",
    ) as viewer:
        vehicle_list = viewer.get("/api/v1/fleet/vehicles")
        vehicle_detail = viewer.get(
            f"/api/v1/fleet/vehicles/{vehicle_id}"
        )

        delivery_list = viewer.get("/api/v1/deliveries")
        delivery_detail = viewer.get(
            f"/api/v1/deliveries/{delivery_id}"
        )

    assert vehicle_list.status_code == 200
    assert vehicle_detail.status_code == 200
    assert delivery_list.status_code == 200
    assert delivery_detail.status_code == 200


def test_operator_cannot_read_fleet_or_delivery_records(
    api_app,
    testing_session_local,
    client,
):
    vehicle = client.post(
        "/api/v1/fleet/vehicles",
        json=vehicle_payload(),
    )
    assert vehicle.status_code == 201
    vehicle_id = vehicle.json()["id"]

    delivery = client.post(
        "/api/v1/deliveries",
        json=delivery_payload(),
    )
    assert delivery.status_code == 201
    delivery_id = delivery.json()["id"]

    with create_role_client(
        api_app,
        testing_session_local,
        "operator",
    ) as operator:
        vehicle_list = operator.get("/api/v1/fleet/vehicles")
        vehicle_detail = operator.get(
            f"/api/v1/fleet/vehicles/{vehicle_id}"
        )

        delivery_list = operator.get("/api/v1/deliveries")
        delivery_detail = operator.get(
            f"/api/v1/deliveries/{delivery_id}"
        )

    assert vehicle_list.status_code == 403
    assert vehicle_detail.status_code == 403
    assert delivery_list.status_code == 403
    assert delivery_detail.status_code == 403


def test_dispatcher_can_create_and_update_fleet_and_deliveries(
    api_app,
    testing_session_local,
):
    with create_role_client(
        api_app,
        testing_session_local,
        "dispatcher",
    ) as dispatcher:
        vehicle_response = dispatcher.post(
            "/api/v1/fleet/vehicles",
            json=vehicle_payload("DISPATCHER-AUTH-001"),
        )

        assert vehicle_response.status_code == 201
        vehicle_id = vehicle_response.json()["id"]

        vehicle_update = dispatcher.patch(
            f"/api/v1/fleet/vehicles/{vehicle_id}",
            json={"status": "maintenance"},
        )

        assert vehicle_update.status_code == 200
        assert vehicle_update.json()["status"] == "maintenance"

        delivery_response = dispatcher.post(
            "/api/v1/deliveries",
            json=delivery_payload("RF-DISPATCHER-AUTH-001"),
        )

        assert delivery_response.status_code == 201
        delivery_id = delivery_response.json()["id"]

        delivery_update = dispatcher.patch(
            f"/api/v1/deliveries/{delivery_id}",
            json={"priority": 5},
        )

        assert delivery_update.status_code == 200
        assert delivery_update.json()["priority"] == 5

        delivery_status = dispatcher.patch(
            f"/api/v1/deliveries/{delivery_id}/status",
            json={"status": "in_transit"},
        )

        assert delivery_status.status_code == 200
        assert delivery_status.json()["status"] == "in_transit"


@pytest.mark.parametrize("role", ["viewer", "operator"])
def test_viewer_and_operator_cannot_create_fleet_or_deliveries(
    api_app,
    testing_session_local,
    role,
):
    with create_role_client(
        api_app,
        testing_session_local,
        role,
    ) as role_client:
        vehicle_response = role_client.post(
            "/api/v1/fleet/vehicles",
            json=vehicle_payload(f"{role.upper()}-CREATE-001"),
        )

        delivery_response = role_client.post(
            "/api/v1/deliveries",
            json=delivery_payload(f"RF-{role.upper()}-CREATE-001"),
        )

    assert vehicle_response.status_code == 403
    assert delivery_response.status_code == 403


@pytest.mark.parametrize("role", ["viewer", "operator"])
def test_viewer_and_operator_cannot_update_fleet_or_deliveries(
    api_app,
    testing_session_local,
    client,
    role,
):
    vehicle = client.post(
        "/api/v1/fleet/vehicles",
        json=vehicle_payload(f"{role.upper()}-UPDATE-001"),
    )
    assert vehicle.status_code == 201
    vehicle_id = vehicle.json()["id"]

    delivery = client.post(
        "/api/v1/deliveries",
        json=delivery_payload(f"RF-{role.upper()}-UPDATE-001"),
    )
    assert delivery.status_code == 201
    delivery_id = delivery.json()["id"]

    with create_role_client(
        api_app,
        testing_session_local,
        role,
    ) as role_client:
        vehicle_update = role_client.patch(
            f"/api/v1/fleet/vehicles/{vehicle_id}",
            json={"status": "maintenance"},
        )

        delivery_update = role_client.patch(
            f"/api/v1/deliveries/{delivery_id}",
            json={"priority": 5},
        )

        delivery_status = role_client.patch(
            f"/api/v1/deliveries/{delivery_id}/status",
            json={"status": "in_transit"},
        )

    assert vehicle_update.status_code == 403
    assert delivery_update.status_code == 403
    assert delivery_status.status_code == 403


def test_authorization_denial_is_logged_without_sensitive_data(
    api_app,
    testing_session_local,
    caplog,
):
    caplog.set_level(logging.WARNING, logger="routeforge")

    @api_app.middleware("http")
    async def test_request_id_middleware(
        request: Request,
        call_next,
    ):
        request_id = str(uuid.uuid4())
        request.state.request_id = request_id

        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        return response

    with testing_session_local() as db:
        user = User(
            email="authorization-log-test@routeforge.test",
            full_name="Authorization Log Test",
            password_hash=get_password_hash("TestPassword123!"),
            role="viewer",
            is_active=True,
        )
        db.add(user)
        db.commit()
        db.refresh(user)

        user_id = user.id
        token = create_access_token(subject=user.id)

    with TestClient(
        api_app,
        headers={"Authorization": f"Bearer {token}"},
    ) as viewer:
        response = viewer.post(
            "/api/v1/fleet/vehicles",
            json=vehicle_payload("AUTH-LOG-TEST-001"),
        )

    assert response.status_code == 403

    request_id = response.headers.get("X-Request-ID")
    assert request_id

    denial_records = [
        record
        for record in caplog.records
        if getattr(record, "event", None) == "authorization_denied"
    ]

    assert len(denial_records) == 1

    record = denial_records[0]

    assert record.user_id == user_id
    assert record.role == "viewer"
    assert record.request_id == request_id

    assert "authorization-log-test@routeforge.test" not in record.getMessage()
    assert "TestPassword123!" not in record.getMessage()
    assert token not in record.getMessage()
