
from datetime import date, datetime, time, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import distinct, func, select
from sqlalchemy.orm import Session

from app.api.v1.dependencies import require_roles
from app.db.session import get_db
from app.models.delivery import Delivery
from app.models.dispatch import DispatchRun
from app.models.fleet import Vehicle
from app.models.route_stop import RouteStop
from app.schemas.analytics import (
    AnalyticsOverview,
    AnalyticsTrendDay,
    AnalyticsTrends,
    RouteAnalytics,
    StopAnalytics,
)


router = APIRouter(
    prefix="/analytics",
    tags=["Analytics"],
    dependencies=[
        Depends(require_roles("admin", "dispatcher", "viewer")),
    ],
)

DISPATCH_STATUSES = (
    "draft",
    "optimized",
    "ready",
    "in_progress",
    "completed",
    "cancelled",
)

DELIVERY_STATUSES = (
    "pending",
    "in_transit",
    "delivered",
    "cancelled",
)

VEHICLE_STATUSES = (
    "active",
    "inactive",
    "maintenance",
    "retired",
)

STOP_STATUSES = (
    "pending",
    "arrived",
    "completed",
    "skipped",
    "cancelled",
)

ACTIVE_DISPATCH_STATUSES = ("ready", "in_progress")


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def normalize_utc(value: datetime) -> datetime:
    """Treat naive database datetimes as UTC."""
    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=timezone.utc)

    return value.astimezone(timezone.utc)


def count_statuses(
    db: Session,
    model,
    status_column,
    known_statuses: tuple[str, ...],
) -> dict[str, int]:
    counts = {item: 0 for item in known_statuses}

    rows = db.execute(
        select(status_column, func.count(model.id))
        .group_by(status_column)
    ).all()

    for item_status, count in rows:
        counts[item_status] = int(count)

    return counts


@router.get(
    "/overview",
    response_model=AnalyticsOverview,
)
def get_analytics_overview(
    db: Session = Depends(get_db),
) -> AnalyticsOverview:
    dispatch_counts = count_statuses(
        db,
        DispatchRun,
        DispatchRun.status,
        DISPATCH_STATUSES,
    )

    delivery_counts = count_statuses(
        db,
        Delivery,
        Delivery.status,
        DELIVERY_STATUSES,
    )

    vehicle_counts = count_statuses(
        db,
        Vehicle,
        Vehicle.status,
        VEHICLE_STATUSES,
    )

    active_vehicles = vehicle_counts["active"]

    vehicles_on_active_dispatch = int(
        db.scalar(
            select(func.count(distinct(DispatchRun.vehicle_id)))
            .join(
                Vehicle,
                Vehicle.id == DispatchRun.vehicle_id,
            )
            .where(
                Vehicle.status == "active",
                DispatchRun.status.in_(ACTIVE_DISPATCH_STATUSES),
            )
        )
        or 0
    )

    utilization = None

    if active_vehicles > 0:
        utilization = round(
            vehicles_on_active_dispatch / active_vehicles * 100,
            2,
        )

    return AnalyticsOverview(
        generated_at=utc_now(),
        dispatch_runs_by_status=dispatch_counts,
        deliveries_by_status=delivery_counts,
        vehicles_by_status=vehicle_counts,
        active_vehicles=active_vehicles,
        vehicles_on_active_dispatch=vehicles_on_active_dispatch,
        fleet_utilization_percent=utilization,
    )


@router.get(
    "/routes",
    response_model=RouteAnalytics,
)
def get_route_analytics(
    db: Session = Depends(get_db),
) -> RouteAnalytics:
    completed_runs = list(
        db.execute(
            select(
                DispatchRun.total_distance_m,
                DispatchRun.optimization_algorithm,
            ).where(DispatchRun.status == "completed")
        ).all()
    )

    distances = [
        float(distance)
        for distance, _ in completed_runs
        if distance is not None
    ]

    algorithm_counts: dict[str, int] = {}

    for _, algorithm in completed_runs:
        key = algorithm or "unknown"
        algorithm_counts[key] = algorithm_counts.get(key, 0) + 1

    total_distance = sum(distances)

    average_distance = (
        total_distance / len(distances)
        if distances
        else None
    )

    return RouteAnalytics(
        generated_at=utc_now(),
        completed_dispatch_runs=len(completed_runs),
        completed_runs_with_planned_distance=len(distances),
        completed_runs_missing_planned_distance=(
            len(completed_runs) - len(distances)
        ),
        completed_planned_distance_total_m=round(
            total_distance,
            3,
        ),
        completed_planned_distance_average_m=(
            round(average_distance, 3)
            if average_distance is not None
            else None
        ),
        completed_runs_by_algorithm=algorithm_counts,
    )


@router.get(
    "/stops",
    response_model=StopAnalytics,
)
def get_stop_analytics(
    db: Session = Depends(get_db),
) -> StopAnalytics:
    stop_counts = count_statuses(
        db,
        RouteStop,
        RouteStop.status,
        STOP_STATUSES,
    )

    completed_rows = db.execute(
        select(
            RouteStop.arrived_at,
            RouteStop.completed_at,
        ).where(RouteStop.status == "completed")
    ).all()

    service_times: list[float] = []

    for arrived_at, completed_at in completed_rows:
        if arrived_at is None or completed_at is None:
            continue

        arrived = normalize_utc(arrived_at)
        completed = normalize_utc(completed_at)

        duration = (completed - arrived).total_seconds()

        if duration < 0:
            continue

        service_times.append(duration)

    completed_count = stop_counts["completed"]
    valid_count = len(service_times)
    total_service_time = sum(service_times)

    average_service_time = (
        total_service_time / valid_count
        if valid_count
        else None
    )

    return StopAnalytics(
        generated_at=utc_now(),
        stops_by_status=stop_counts,
        total_stops=sum(stop_counts.values()),
        completed_stops=completed_count,
        completed_stops_with_valid_service_time=valid_count,
        completed_stops_without_valid_service_time=(
            completed_count - valid_count
        ),
        average_service_time_s=(
            round(average_service_time, 3)
            if average_service_time is not None
            else None
        ),
        total_service_time_s=round(total_service_time, 3),
    )


@router.get(
    "/trends",
    response_model=AnalyticsTrends,
)
def get_analytics_trends(
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    db: Session = Depends(get_db),
) -> AnalyticsTrends:
    if (start_date is None) != (end_date is None):
        raise HTTPException(
            status_code=422,
            detail="Both start_date and end_date must be provided together.",
        )

    if start_date is None:
        end_date = utc_now().date()
        start_date = end_date - timedelta(days=29)

    assert start_date is not None
    assert end_date is not None

    if end_date < start_date:
        raise HTTPException(
            status_code=422,
            detail="end_date must be on or after start_date.",
        )

    if (end_date - start_date).days > 365:
        raise HTTPException(
            status_code=422,
            detail="The requested date range cannot exceed 366 days.",
        )

    start_datetime = datetime.combine(
        start_date,
        time.min,
        tzinfo=timezone.utc,
    )

    end_datetime_exclusive = datetime.combine(
        end_date + timedelta(days=1),
        time.min,
        tzinfo=timezone.utc,
    )

    dispatch_dates = db.scalars(
        select(DispatchRun.created_at).where(
            DispatchRun.created_at >= start_datetime,
            DispatchRun.created_at < end_datetime_exclusive,
        )
    ).all()

    delivery_dates = db.scalars(
        select(Delivery.created_at).where(
            Delivery.created_at >= start_datetime,
            Delivery.created_at < end_datetime_exclusive,
        )
    ).all()

    stop_completion_dates = db.scalars(
        select(RouteStop.completed_at).where(
            RouteStop.status == "completed",
            RouteStop.completed_at.is_not(None),
            RouteStop.completed_at >= start_datetime,
            RouteStop.completed_at < end_datetime_exclusive,
        )
    ).all()

    dispatch_counts: dict[date, int] = {}
    delivery_counts: dict[date, int] = {}
    stop_counts: dict[date, int] = {}

    for value in dispatch_dates:
        day = normalize_utc(value).date()
        dispatch_counts[day] = dispatch_counts.get(day, 0) + 1

    for value in delivery_dates:
        day = normalize_utc(value).date()
        delivery_counts[day] = delivery_counts.get(day, 0) + 1

    for value in stop_completion_dates:
        day = normalize_utc(value).date()
        stop_counts[day] = stop_counts.get(day, 0) + 1

    trend_days = []
    current_day = start_date

    while current_day <= end_date:
        trend_days.append(
            AnalyticsTrendDay(
                date=current_day,
                dispatches_created=dispatch_counts.get(
                    current_day,
                    0,
                ),
                deliveries_created=delivery_counts.get(
                    current_day,
                    0,
                ),
                stops_completed=stop_counts.get(
                    current_day,
                    0,
                ),
            )
        )

        current_day += timedelta(days=1)

    return AnalyticsTrends(
        generated_at=utc_now(),
        start_date=start_date,
        end_date=end_date,
        days=trend_days,
    )
