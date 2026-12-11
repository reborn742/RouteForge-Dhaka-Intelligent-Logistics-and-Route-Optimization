
import pytest
from sqlalchemy import event, select
from sqlalchemy.orm import Session

from app.models.audit_log import AuditLog
from app.models.route_stop import RouteStop


def test_assignment_rolls_back_after_unexpected_failure(
    client,
    monkeypatch,
    testing_session_local,
):
    vehicle_response = client.post(
        "/api/v1/fleet/vehicles",
        json={
            "registration_number": "DHAKA-ROLLBACK-001",
            "vehicle_type": "van",
            "payload_capacity_kg": 500,
            "status": "active",
        },
    )
    assert vehicle_response.status_code == 201
    vehicle_id = vehicle_response.json()["id"]

    delivery_response = client.post(
        "/api/v1/deliveries",
        json={
            "reference_code": "DEL-ROLLBACK-001",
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
    assert delivery_response.status_code == 201
    delivery_id = delivery_response.json()["id"]

    run_response = client.post(
        "/api/v1/dispatch/runs",
        json={
            "vehicle_id": vehicle_id,
            "start_latitude": 23.7925,
            "start_longitude": 90.4078,
        },
    )
    assert run_response.status_code == 201
    run_id = run_response.json()["id"]

    def fail_before_route_stop_commit(
        session,
        flush_context,
        instances,
    ):
        pending_stops = [
            item
            for item in session.new
            if isinstance(item, RouteStop)
        ]

        if any(stop.stop_type == "delivery" for stop in pending_stops):
            raise RuntimeError("Injected assignment transaction failure")

    event.listen(
        Session,
        "before_flush",
        fail_before_route_stop_commit,
    )

    try:
        with pytest.raises(
            RuntimeError,
            match="Injected assignment transaction failure",
        ):
            client.post(
                f"/api/v1/dispatch/runs/{run_id}/assignments",
                json={"delivery_id": delivery_id},
            )
    finally:
        event.remove(
            Session,
            "before_flush",
            fail_before_route_stop_commit,
        )

    detail_response = client.get(
        f"/api/v1/dispatch/runs/{run_id}"
    )
    assert detail_response.status_code == 200

    detail = detail_response.json()

    assert detail["assignments"] == []
    assert detail["stops"] == []

    delivery_check = client.get(
        f"/api/v1/deliveries/{delivery_id}"
    )
    assert delivery_check.status_code == 200
    assert delivery_check.json()["status"] == "pending"

    with testing_session_local() as db:
        assignment_events = list(
            db.scalars(
                select(AuditLog).where(
                    AuditLog.action == "delivery.assigned",
                    AuditLog.details["dispatch_run_id"].as_integer() == run_id,
                )
            ).all()
        )

    assert assignment_events == []
