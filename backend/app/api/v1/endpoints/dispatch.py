
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.delivery import Delivery
from app.models.delivery_assignment import DeliveryAssignment
from app.models.dispatch import DispatchRun
from app.models.fleet import Vehicle
from app.models.route_stop import RouteStop
from app.schemas.dispatch import (
    AssignmentCreate,
    DeliveryAssignmentRead,
    DispatchRunCreate,
    DispatchRunDetail,
    DispatchRunRead,
    RouteStopRead,
)


router = APIRouter(prefix="/dispatch/runs", tags=["Dispatch"])

ACTIVE_ASSIGNMENT_STATUSES = ("assigned", "in_progress")

NON_TERMINAL_RUN_STATUSES = (
    "draft",
    "optimized",
    "ready",
    "in_progress",
)


def begin_write_transaction(db: Session) -> None:
    """
    Serialize SQLite write workflows.

    PostgreSQL uses row-level locks in the individual queries.
    """
    if db.get_bind().dialect.name == "sqlite":
        db.execute(text("BEGIN IMMEDIATE"))


def get_run_or_404(
    dispatch_run_id: int,
    db: Session,
    *,
    lock: bool = False,
) -> DispatchRun:
    query = select(DispatchRun).where(
        DispatchRun.id == dispatch_run_id
    )

    if lock and db.get_bind().dialect.name != "sqlite":
        query = query.with_for_update()

    run = db.scalar(query)

    if run is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dispatch run not found.",
        )

    return run


def get_assignment_or_404(
    assignment_id: int,
    dispatch_run_id: int,
    db: Session,
) -> DeliveryAssignment:
    assignment = db.scalar(
        select(DeliveryAssignment).where(
            DeliveryAssignment.id == assignment_id,
            DeliveryAssignment.dispatch_run_id == dispatch_run_id,
        )
    )

    if assignment is None:
        raise HTTPException(
            status_code=404,
            detail="Delivery assignment not found.",
        )

    return assignment


@router.post(
    "",
    response_model=DispatchRunRead,
    status_code=status.HTTP_201_CREATED,
)
def create_dispatch_run(
    payload: DispatchRunCreate,
    db: Session = Depends(get_db),
) -> DispatchRun:
    try:
        begin_write_transaction(db)

        vehicle_query = select(Vehicle).where(
            Vehicle.id == payload.vehicle_id
        )

        if db.get_bind().dialect.name != "sqlite":
            vehicle_query = vehicle_query.with_for_update()

        vehicle = db.scalar(vehicle_query)

        if vehicle is None:
            raise HTTPException(404, detail="Vehicle not found.")

        if vehicle.status != "active":
            raise HTTPException(
                409,
                detail="Only active vehicles can be assigned to dispatch runs.",
            )

        existing_run = db.scalar(
            select(DispatchRun.id).where(
                DispatchRun.vehicle_id == vehicle.id,
                DispatchRun.status.in_(NON_TERMINAL_RUN_STATUSES),
            ).limit(1)
        )

        if existing_run is not None:
            raise HTTPException(
                409,
                detail="This vehicle already has a non-terminal dispatch run.",
            )

        run = DispatchRun(
            **payload.model_dump(),
            status="draft",
        )

        db.add(run)
        db.commit()
        db.refresh(run)

        return run

    except HTTPException:
        db.rollback()
        raise

    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            409,
            detail="The dispatch run conflicts with an existing database record.",
        ) from exc


@router.get(
    "",
    response_model=list[DispatchRunRead],
)
def list_dispatch_runs(
    run_status: str | None = Query(
        default=None,
        alias="status",
        pattern="^(draft|optimized|ready|in_progress|completed|cancelled)$",
    ),
    vehicle_id: int | None = Query(default=None, gt=0),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> list[DispatchRun]:
    query = select(DispatchRun)

    if run_status is not None:
        query = query.where(DispatchRun.status == run_status)

    if vehicle_id is not None:
        query = query.where(DispatchRun.vehicle_id == vehicle_id)

    query = (
        query
        .order_by(DispatchRun.created_at.desc(), DispatchRun.id.desc())
        .offset(offset)
        .limit(limit)
    )

    return list(db.scalars(query).all())


@router.get(
    "/{dispatch_run_id}",
    response_model=DispatchRunDetail,
)
def get_dispatch_run(
    dispatch_run_id: int,
    db: Session = Depends(get_db),
) -> DispatchRunDetail:
    run = get_run_or_404(dispatch_run_id, db)

    assignments = db.scalars(
        select(DeliveryAssignment)
        .where(DeliveryAssignment.dispatch_run_id == run.id)
        .order_by(DeliveryAssignment.id)
    ).all()

    stops = db.scalars(
        select(RouteStop)
        .where(RouteStop.dispatch_run_id == run.id)
        .order_by(RouteStop.sequence, RouteStop.id)
    ).all()

    return DispatchRunDetail(
        **DispatchRunRead.model_validate(run).model_dump(),
        assignments=[
            DeliveryAssignmentRead.model_validate(item)
            for item in assignments
        ],
        stops=[
            RouteStopRead.model_validate(item)
            for item in stops
        ],
    )


@router.post(
    "/{dispatch_run_id}/assignments",
    response_model=DeliveryAssignmentRead,
    status_code=status.HTTP_201_CREATED,
)
def assign_delivery(
    dispatch_run_id: int,
    payload: AssignmentCreate,
    db: Session = Depends(get_db),
) -> DeliveryAssignment:
    try:
        begin_write_transaction(db)

        run = get_run_or_404(
            dispatch_run_id,
            db,
            lock=True,
        )

        if run.status != "draft":
            raise HTTPException(
                409,
                detail="Deliveries can only be assigned to draft dispatch runs.",
            )

        vehicle_query = select(Vehicle).where(
            Vehicle.id == run.vehicle_id
        )

        if db.get_bind().dialect.name != "sqlite":
            vehicle_query = vehicle_query.with_for_update()

        vehicle = db.scalar(vehicle_query)

        if vehicle is None or vehicle.status != "active":
            raise HTTPException(
                409,
                detail="The dispatch vehicle is not active.",
            )

        delivery_query = select(Delivery).where(
            Delivery.id == payload.delivery_id
        )

        if db.get_bind().dialect.name != "sqlite":
            delivery_query = delivery_query.with_for_update()

        delivery = db.scalar(delivery_query)

        if delivery is None:
            raise HTTPException(404, detail="Delivery not found.")

        if delivery.status != "pending":
            raise HTTPException(
                409,
                detail="Only pending deliveries can be assigned.",
            )

        if delivery.weight_kg > vehicle.payload_capacity_kg:
            raise HTTPException(
                422,
                detail=(
                    "Delivery weight exceeds the vehicle's payload capacity."
                ),
            )

        existing_assignment = db.scalar(
            select(DeliveryAssignment.id).where(
                DeliveryAssignment.delivery_id == delivery.id,
                DeliveryAssignment.status.in_(
                    ACTIVE_ASSIGNMENT_STATUSES
                ),
            ).limit(1)
        )

        if existing_assignment is not None:
            raise HTTPException(
                409,
                detail="This delivery already has an active assignment.",
            )

        assignment = DeliveryAssignment(
            dispatch_run_id=run.id,
            delivery_id=delivery.id,
            status="assigned",
        )

        db.add(assignment)
        db.flush()

        pickup_stop = RouteStop(
            dispatch_run_id=run.id,
            assignment_id=assignment.id,
            stop_type="pickup",
            sequence=None,
            address=delivery.pickup_address,
            latitude=delivery.pickup_latitude,
            longitude=delivery.pickup_longitude,
            status="pending",
        )

        delivery_stop = RouteStop(
            dispatch_run_id=run.id,
            assignment_id=assignment.id,
            stop_type="delivery",
            sequence=None,
            address=delivery.delivery_address,
            latitude=delivery.delivery_latitude,
            longitude=delivery.delivery_longitude,
            status="pending",
        )

        db.add_all([pickup_stop, delivery_stop])
        db.commit()
        db.refresh(assignment)

        return assignment

    except HTTPException:
        db.rollback()
        raise

    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            409,
            detail=(
                "The assignment conflicts with an existing active assignment "
                "or database constraint."
            ),
        ) from exc


@router.delete(
    "/{dispatch_run_id}/assignments/{assignment_id}",
    response_model=DeliveryAssignmentRead,
)
def cancel_assignment(
    dispatch_run_id: int,
    assignment_id: int,
    db: Session = Depends(get_db),
) -> DeliveryAssignment:
    try:
        begin_write_transaction(db)

        run = get_run_or_404(
            dispatch_run_id,
            db,
            lock=True,
        )

        if run.status != "draft":
            raise HTTPException(
                409,
                detail="Assignments can only be cancelled on draft runs.",
            )

        assignment = get_assignment_or_404(
            assignment_id,
            dispatch_run_id,
            db,
        )

        if assignment.status != "assigned":
            raise HTTPException(
                409,
                detail="Only assigned deliveries can be cancelled.",
            )

        assignment.status = "cancelled"

        stops = db.scalars(
            select(RouteStop).where(
                RouteStop.assignment_id == assignment.id
            )
        ).all()

        for stop in stops:
            stop.status = "cancelled"

        db.commit()
        db.refresh(assignment)

        return assignment

    except HTTPException:
        db.rollback()
        raise

    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            409,
            detail="The assignment could not be cancelled.",
        ) from exc
