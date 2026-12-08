
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models.delivery import Delivery
from app.models.delivery_assignment import DeliveryAssignment
from app.models.dispatch import DispatchRun
from app.models.fleet import Vehicle
from app.models.route_stop import RouteStop


def seed_analytics_data(test_engine):
    timestamp = datetime(2026, 12, 8, 10, 0, tzinfo=timezone.utc)

    with Session(test_engine) as db:
        vehicle = Vehicle(
            registration_number="RF-ANALYTICS-001",
            vehicle_type="van",
            payload_capacity_kg=500,
            status="active",
        )
        maintenance_vehicle = Vehicle(
            registration_number="RF-ANALYTICS-002",
            vehicle_type="truck",
            payload_capacity_kg=1000,
            status="maintenance",
        )

        db.add_all([vehicle, maintenance_vehicle])
        db.flush()

        completed_run = DispatchRun(
            vehicle_id=vehicle.id,
            status="completed",
            start_latitude=23.7925,
            start_longitude=90.4078,
            total_distance_m=2500.0,
            estimated_duration_s=None,
            optimization_algorithm="nearest_feasible_neighbor",
            optimized_at=timestamp,
            created_at=timestamp,
            updated_at=timestamp,
        )

        active_run = DispatchRun(
            vehicle_id=vehicle.id,
            status="in_progress",
            start_latitude=23.7925,
            start_longitude=90.4078,
            total_distance_m=None,
            estimated_duration_s=None,
            created_at=timestamp,
            updated_at=timestamp,
        )

        db.add_all([completed_run, active_run])
        db.flush()

        delivery = Delivery(
            reference_code="RF-ANALYTICS-DEL-001",
            pickup_address="Gulshan, Dhaka",
            pickup_latitude=23.7925,
            pickup_longitude=90.4078,
            delivery_address="Badda, Dhaka",
            delivery_latitude=23.7806,
            delivery_longitude=90.4250,
            weight_kg=100,
            priority=3,
            status="delivered",
            created_at=timestamp,
            updated_at=timestamp,
        )

        db.add(delivery)
        db.flush()

        assignment = DeliveryAssignment(
            dispatch_run_id=completed_run.id,
            delivery_id=delivery.id,
            status="completed",
            assigned_at=timestamp,
            updated_at=timestamp,
        )

        db.add(assignment)
        db.flush()

        completed_pickup = RouteStop(
            dispatch_run_id=completed_run.id,
            assignment_id=assignment.id,
            stop_type="pickup",
            sequence=1,
            address="Gulshan, Dhaka",
            latitude=23.7925,
            longitude=90.4078,
            status="completed",
            arrived_at=timestamp,
            completed_at=timestamp.replace(minute=5),
            created_at=timestamp,
        )

        completed_delivery = RouteStop(
            dispatch_run_id=completed_run.id,
            assignment_id=assignment.id,
            stop_type="delivery",
            sequence=2,
            address="Badda, Dhaka",
            latitude=23.7806,
            longitude=90.4250,
            status="completed",
            arrived_at=None,
            completed_at=None,
            created_at=timestamp,
        )

        db.add_all([completed_pickup, completed_delivery])
        db.commit()


def test_analytics_overview_returns_database_counts(client, test_engine):
    seed_analytics_data(test_engine)

    response = client.get("/api/v1/analytics/overview")

    assert response.status_code == 200
    data = response.json()

    assert data["dispatch_runs_by_status"]["completed"] == 1
    assert data["dispatch_runs_by_status"]["in_progress"] == 1
    assert data["deliveries_by_status"]["delivered"] == 1

    assert data["vehicles_by_status"]["active"] == 1
    assert data["vehicles_by_status"]["maintenance"] == 1

    assert data["active_vehicles"] == 1
    assert data["vehicles_on_active_dispatch"] == 1
    assert data["fleet_utilization_percent"] == 100.0


def test_route_analytics_excludes_missing_distances(client, test_engine):
    seed_analytics_data(test_engine)

    response = client.get("/api/v1/analytics/routes")

    assert response.status_code == 200
    data = response.json()

    assert data["completed_dispatch_runs"] == 1
    assert data["completed_runs_with_planned_distance"] == 1
    assert data["completed_runs_missing_planned_distance"] == 0
    assert data["completed_planned_distance_total_m"] == 2500.0
    assert data["completed_planned_distance_average_m"] == 2500.0
    assert data["completed_runs_by_algorithm"] == {
        "nearest_feasible_neighbor": 1
    }


def test_stop_analytics_excludes_missing_service_times(client, test_engine):
    seed_analytics_data(test_engine)

    response = client.get("/api/v1/analytics/stops")

    assert response.status_code == 200
    data = response.json()

    assert data["total_stops"] == 2
    assert data["completed_stops"] == 2
    assert data["completed_stops_with_valid_service_time"] == 1
    assert data["completed_stops_without_valid_service_time"] == 1
    assert data["average_service_time_s"] == 300.0
    assert data["total_service_time_s"] == 300.0


def test_trends_count_created_records_and_completed_stops(
    client,
    test_engine,
):
    seed_analytics_data(test_engine)

    response = client.get(
        "/api/v1/analytics/trends",
        params={
            "start_date": "2026-12-08",
            "end_date": "2026-12-08",
        },
    )

    assert response.status_code == 200
    data = response.json()

    assert data["start_date"] == "2026-12-08"
    assert data["end_date"] == "2026-12-08"
    assert len(data["days"]) == 1

    day = data["days"][0]

    assert day["dispatches_created"] == 2
    assert day["deliveries_created"] == 1
    assert day["stops_completed"] == 1


def test_trends_reject_incomplete_date_range(client):
    response = client.get(
        "/api/v1/analytics/trends",
        params={"start_date": "2026-12-01"},
    )

    assert response.status_code == 422


def test_trends_reject_reversed_date_range(client):
    response = client.get(
        "/api/v1/analytics/trends",
        params={
            "start_date": "2026-12-10",
            "end_date": "2026-12-01",
        },
    )

    assert response.status_code == 422


def test_trends_reject_ranges_over_366_days(client):
    response = client.get(
        "/api/v1/analytics/trends",
        params={
            "start_date": "2025-01-01",
            "end_date": "2026-01-02",
        },
    )

    assert response.status_code == 422


def test_empty_analytics_returns_valid_zero_counts(client):
    overview = client.get("/api/v1/analytics/overview")
    routes = client.get("/api/v1/analytics/routes")
    stops = client.get("/api/v1/analytics/stops")

    assert overview.status_code == 200
    assert routes.status_code == 200
    assert stops.status_code == 200

    assert overview.json()["active_vehicles"] == 0
    assert overview.json()["fleet_utilization_percent"] is None

    assert routes.json()["completed_dispatch_runs"] == 0
    assert routes.json()["completed_planned_distance_average_m"] is None

    assert stops.json()["total_stops"] == 0
    assert stops.json()["average_service_time_s"] is None
