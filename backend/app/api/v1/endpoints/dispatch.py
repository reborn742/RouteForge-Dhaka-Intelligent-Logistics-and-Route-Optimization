
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.algorithms.route_optimization.engine import (
    DeliveryInput,
    optimize_delivery_route,
)
from app.api.v1.dependencies import get_current_user
from app.api.v1.dispatch_permissions import (
    authorize_dispatch_request,
    get_operator_vehicle_ids,
)
from app.core.audit import record_audit_event
from app.db.session import get_db
from app.geospatial.graph import (
    load_operating_boundary,
    load_road_graph,
)
from app.models.delivery import Delivery
from app.models.delivery_assignment import DeliveryAssignment
from app.models.dispatch import DispatchRun
from app.models.fleet import Vehicle
from app.models.route_stop import RouteStop
from app.models.user import User
from app.schemas.dispatch import (
    AssignmentCreate,
    DeliveryAssignmentRead,
    DispatchRunCreate,
    DispatchRunDetail,
    DispatchRunRead,
    RouteStopRead,
)


router = APIRouter(
    prefix="/dispatch/runs",
    tags=["Dispatch"],
    dependencies=[Depends(authorize_dispatch_request)],
)

ACTIVE_ASSIGNMENT_STATUSES = ("assigned", "in_progress")

NON_TERMINAL_RUN_STATUSES = (
    "draft",
    "optimized",
    "ready",
    "in_progress",
)


def get_request_id(request: Request) -> str | None:
    return getattr(request.state, "request_id", None)


def audit_dispatch_event(
    db: Session,
    request: Request,
    actor: User,
    *,
    action: str,
    resource_type: str,
    resource_id: int | str,
    details: dict | None = None,
) -> None:
    record_audit_event(
        db,
        actor=actor,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        request_id=get_request_id(request),
        details=details,
    )


def begin_write_transaction(db: Session) -> None:
    """Serialize SQLite write workflows."""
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
            status_code=404,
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


def get_stop_or_404(
    stop_id: int,
    dispatch_run_id: int,
    db: Session,
    *,
    lock: bool = False,
) -> RouteStop:
    query = select(RouteStop).where(
        RouteStop.id == stop_id,
        RouteStop.dispatch_run_id == dispatch_run_id,
    )

    if lock and db.get_bind().dialect.name != "sqlite":
        query = query.with_for_update()

    stop = db.scalar(query)

    if stop is None:
        raise HTTPException(
            status_code=404,
            detail="Route stop not found.",
        )

    return stop


def get_ordered_stops(
    dispatch_run_id: int,
    db: Session,
) -> list[RouteStop]:
    """Return every stop, including cancelled stops, for dispatch details."""
    return list(
        db.scalars(
            select(RouteStop)
            .where(RouteStop.dispatch_run_id == dispatch_run_id)
            .order_by(RouteStop.sequence, RouteStop.id)
        ).all()
    )


def get_executable_stops(
    dispatch_run_id: int,
    db: Session,
) -> list[RouteStop]:
    """Return route stops that participate in execution."""
    return list(
        db.scalars(
            select(RouteStop)
            .where(
                RouteStop.dispatch_run_id == dispatch_run_id,
                RouteStop.status != "cancelled",
            )
            .order_by(RouteStop.sequence, RouteStop.id)
        ).all()
    )


def get_next_incomplete_stop(
    stops: list[RouteStop],
) -> RouteStop | None:
    for stop in stops:
        if stop.status != "completed":
            return stop

    return None


def build_dispatch_run_detail(
    run: DispatchRun,
    db: Session,
) -> DispatchRunDetail:
    assignments = db.scalars(
        select(DeliveryAssignment)
        .where(DeliveryAssignment.dispatch_run_id == run.id)
        .order_by(DeliveryAssignment.id)
    ).all()

    stops = get_ordered_stops(run.id, db)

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


def validate_route_for_execution(
    run: DispatchRun,
    db: Session,
) -> list[RouteStop]:
    """
    Validate the active optimized route before execution.

    Cancelled assignments and their cancelled stops remain in dispatch
    history but are excluded from route sequencing and execution.
    """
    assignment_query = (
        select(DeliveryAssignment)
        .where(DeliveryAssignment.dispatch_run_id == run.id)
        .order_by(DeliveryAssignment.id)
    )

    if db.get_bind().dialect.name != "sqlite":
        assignment_query = assignment_query.with_for_update()

    assignments = list(db.scalars(assignment_query).all())

    if not assignments:
        raise HTTPException(
            409,
            detail="A dispatch run needs at least one assigned delivery.",
        )

    invalid_assignments = [
        item
        for item in assignments
        if item.status not in {"assigned", "cancelled"}
    ]

    if invalid_assignments:
        raise HTTPException(
            409,
            detail="The route contains assignments that cannot be executed.",
        )

    active_assignments = [
        item for item in assignments
        if item.status == "assigned"
    ]

    cancelled_assignments = [
        item for item in assignments
        if item.status == "cancelled"
    ]

    if not active_assignments:
        raise HTTPException(
            409,
            detail="A dispatch run needs at least one active assigned delivery.",
        )

    active_assignment_ids = {
        item.id for item in active_assignments
    }

    cancelled_assignment_ids = {
        item.id for item in cancelled_assignments
    }

    all_stops = get_ordered_stops(run.id, db)

    for stop in all_stops:
        if (
            stop.assignment_id in cancelled_assignment_ids
            and stop.status != "cancelled"
        ):
            raise HTTPException(
                409,
                detail="Cancelled assignments must have cancelled route stops.",
            )

    stops = get_executable_stops(run.id, db)

    if len(stops) != len(active_assignments) * 2:
        raise HTTPException(
            409,
            detail="The optimized route does not contain exactly two stops per active assignment.",
        )

    if any(stop.status != "pending" for stop in stops):
        raise HTTPException(
            409,
            detail="All active route stops must be pending before execution.",
        )

    if any(stop.sequence is None for stop in stops):
        raise HTTPException(
            409,
            detail="The route contains stops without an optimized sequence.",
        )

    sequences = [stop.sequence for stop in stops]

    if sequences != list(range(1, len(stops) + 1)):
        raise HTTPException(
            409,
            detail="The route stop sequence is incomplete or invalid.",
        )

    if any(
        stop.assignment_id not in active_assignment_ids
        for stop in stops
    ):
        raise HTTPException(
            409,
            detail="The route contains a stop without a matching active assignment.",
        )

    stops_by_assignment: dict[int, dict[str, RouteStop]] = {}

    for stop in stops:
        assignment_stops = stops_by_assignment.setdefault(
            stop.assignment_id,
            {},
        )

        if stop.stop_type in assignment_stops:
            raise HTTPException(
                409,
                detail="An assignment contains duplicate route stop types.",
            )

        assignment_stops[stop.stop_type] = stop

    if set(stops_by_assignment) != active_assignment_ids:
        raise HTTPException(
            409,
            detail="The route stops do not match the active dispatch assignments.",
        )

    for assignment in active_assignments:
        assignment_stops = stops_by_assignment[assignment.id]

        if set(assignment_stops) != {"pickup", "delivery"}:
            raise HTTPException(
                409,
                detail="Every active assignment must have one pickup and one delivery stop.",
            )

        pickup = assignment_stops["pickup"]
        delivery_stop = assignment_stops["delivery"]

        if pickup.sequence >= delivery_stop.sequence:
            raise HTTPException(
                409,
                detail="Every pickup must appear before its corresponding delivery.",
            )

        delivery_query = select(Delivery).where(
            Delivery.id == assignment.delivery_id
        )

        if db.get_bind().dialect.name != "sqlite":
            delivery_query = delivery_query.with_for_update()

        delivery_record = db.scalar(delivery_query)

        if (
            delivery_record is None
            or delivery_record.status != "pending"
        ):
            raise HTTPException(
                409,
                detail="Every active assigned delivery must still be pending.",
            )

    return stops


def validate_next_stop(
    stop: RouteStop,
    stops: list[RouteStop],
) -> None:
    next_stop = get_next_incomplete_stop(stops)

    if next_stop is None:
        raise HTTPException(
            409,
            detail="All route stops have already been completed.",
        )

    if next_stop.id != stop.id:
        raise HTTPException(
            409,
            detail="Route stops must be executed in their optimized sequence.",
        )


@router.post(
    "",
    response_model=DispatchRunRead,
    status_code=status.HTTP_201_CREATED,
)
def create_dispatch_run(
    payload: DispatchRunCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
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
        db.flush()

        audit_dispatch_event(
            db,
            request,
            current_user,
            action="dispatch_run.created",
            resource_type="dispatch_run",
            resource_id=run.id,
            details={
                "vehicle_id": run.vehicle_id,
                "status": run.status,
            },
        )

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
    current_user: User = Depends(get_current_user),
) -> list[DispatchRun]:
    query = select(DispatchRun)

    if current_user.role == "operator":
        assigned_vehicle_ids = get_operator_vehicle_ids(
            current_user.id,
            db,
        )

        if not assigned_vehicle_ids:
            return []

        query = query.where(
            DispatchRun.vehicle_id.in_(assigned_vehicle_ids)
        )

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
    return build_dispatch_run_detail(run, db)


@router.post(
    "/{dispatch_run_id}/optimize",
    response_model=DispatchRunDetail,
)
def optimize_dispatch_run(
    dispatch_run_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> DispatchRunDetail:
    """Optimize a draft run and persist its ordered route stops."""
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
                detail="Only draft dispatch runs can be optimized.",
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

        all_assignments = db.scalars(
            select(DeliveryAssignment)
            .where(DeliveryAssignment.dispatch_run_id == run.id)
            .order_by(DeliveryAssignment.id)
        ).all()

        invalid_assignments = [
            assignment
            for assignment in all_assignments
            if assignment.status not in {"assigned", "cancelled"}
        ]

        if invalid_assignments:
            raise HTTPException(
                409,
                detail="The run contains assignments that cannot be optimized.",
            )

        assignments = [
            assignment
            for assignment in all_assignments
            if assignment.status == "assigned"
        ]

        delivery_inputs: list[DeliveryInput] = []
        assignment_by_delivery_id: dict[int, DeliveryAssignment] = {}

        for assignment in assignments:
            delivery_query = select(Delivery).where(
                Delivery.id == assignment.delivery_id
            )

            if db.get_bind().dialect.name != "sqlite":
                delivery_query = delivery_query.with_for_update()

            delivery = db.scalar(delivery_query)

            if delivery is None:
                raise HTTPException(
                    409,
                    detail="An assigned delivery no longer exists.",
                )

            if delivery.status != "pending":
                raise HTTPException(
                    409,
                    detail=f"Delivery {delivery.id} is no longer pending.",
                )

            if delivery.weight_kg > vehicle.payload_capacity_kg:
                raise HTTPException(
                    422,
                    detail=(
                        f"Delivery {delivery.id} exceeds the vehicle's "
                        "payload capacity."
                    ),
                )

            assignment_by_delivery_id[delivery.id] = assignment

            delivery_inputs.append(
                DeliveryInput(
                    delivery_id=delivery.id,
                    pickup_address=delivery.pickup_address,
                    pickup_latitude=delivery.pickup_latitude,
                    pickup_longitude=delivery.pickup_longitude,
                    delivery_address=delivery.delivery_address,
                    delivery_latitude=delivery.delivery_latitude,
                    delivery_longitude=delivery.delivery_longitude,
                    weight_kg=delivery.weight_kg,
                    priority=delivery.priority,
                )
            )

        active_assignment_ids = {
            assignment.id for assignment in assignments
        }

        active_stops = []

        if active_assignment_ids:
            active_stops = db.scalars(
                select(RouteStop)
                .where(
                    RouteStop.dispatch_run_id == run.id,
                    RouteStop.assignment_id.in_(active_assignment_ids),
                )
                .order_by(RouteStop.id)
            ).all()

        stops_by_assignment_and_type = {
            (stop.assignment_id, stop.stop_type): stop
            for stop in active_stops
        }

        expected_stop_keys = {
            (assignment.id, stop_type)
            for assignment in assignments
            for stop_type in ("pickup", "delivery")
        }

        if set(stops_by_assignment_and_type) != expected_stop_keys:
            raise HTTPException(
                409,
                detail="The run's route stops do not match its active assignments.",
            )

        if any(stop.status != "pending" for stop in active_stops):
            raise HTTPException(
                409,
                detail="Only pending route stops can be optimized.",
            )

        try:
            graph = load_road_graph()
            boundary = load_operating_boundary()
        except (FileNotFoundError, OSError, ValueError) as exc:
            raise HTTPException(
                503,
                detail="The Dhaka road network or operating boundary is unavailable.",
            ) from exc

        try:
            result = optimize_delivery_route(
                graph,
                start_latitude=run.start_latitude,
                start_longitude=run.start_longitude,
                end_latitude=run.end_latitude,
                end_longitude=run.end_longitude,
                deliveries=delivery_inputs,
                vehicle_capacity_kg=vehicle.payload_capacity_kg,
                boundary=boundary,
            )
        except ValueError as exc:
            raise HTTPException(422, detail=str(exc)) from exc

        for stop in active_stops:
            stop.sequence = None

        db.flush()

        for optimized_stop in result.stops:
            assignment = assignment_by_delivery_id.get(
                optimized_stop.delivery_id
            )

            if assignment is None:
                raise HTTPException(
                    500,
                    detail="The optimizer returned an unknown delivery.",
                )

            route_stop = stops_by_assignment_and_type.get(
                (assignment.id, optimized_stop.stop_type)
            )

            if route_stop is None:
                raise HTTPException(
                    500,
                    detail="The optimizer returned an unknown route stop.",
                )

            route_stop.sequence = optimized_stop.sequence

        if len(result.stops) != len(active_stops):
            raise HTTPException(
                500,
                detail="The optimizer returned an incomplete stop sequence.",
            )

        run.total_distance_m = result.total_distance_m
        run.estimated_duration_s = None
        run.optimization_algorithm = result.algorithm
        run.optimized_at = datetime.now(timezone.utc)
        run.status = "optimized"

        audit_dispatch_event(
            db,
            request,
            current_user,
            action="dispatch_run.optimized",
            resource_type="dispatch_run",
            resource_id=run.id,
            details={
                "algorithm": result.algorithm,
                "total_distance_m": result.total_distance_m,
                "active_assignment_count": len(assignments),
                "stop_count": len(result.stops),
                "status": run.status,
            },
        )

        db.commit()
        db.refresh(run)

        return build_dispatch_run_detail(run, db)

    except HTTPException:
        db.rollback()
        raise

    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            409,
            detail="The optimized route conflicts with a database constraint.",
        ) from exc

    except Exception:
        db.rollback()
        raise


@router.post(
    "/{dispatch_run_id}/assignments",
    response_model=DeliveryAssignmentRead,
    status_code=status.HTTP_201_CREATED,
)
def assign_delivery(
    dispatch_run_id: int,
    payload: AssignmentCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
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
                detail="Delivery weight exceeds the vehicle's payload capacity.",
            )

        existing_assignment = db.scalar(
            select(DeliveryAssignment.id).where(
                DeliveryAssignment.delivery_id == delivery.id,
                DeliveryAssignment.status.in_(ACTIVE_ASSIGNMENT_STATUSES),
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

        audit_dispatch_event(
            db,
            request,
            current_user,
            action="delivery.assigned",
            resource_type="delivery_assignment",
            resource_id=assignment.id,
            details={
                "dispatch_run_id": run.id,
                "delivery_id": delivery.id,
                "vehicle_id": run.vehicle_id,
                "status": assignment.status,
            },
        )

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
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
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

        audit_dispatch_event(
            db,
            request,
            current_user,
            action="delivery_assignment.cancelled",
            resource_type="delivery_assignment",
            resource_id=assignment.id,
            details={
                "dispatch_run_id": run.id,
                "delivery_id": assignment.delivery_id,
                "cancelled_stop_count": len(stops),
                "status": assignment.status,
            },
        )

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


@router.post(
    "/{dispatch_run_id}/ready",
    response_model=DispatchRunDetail,
)
def mark_dispatch_run_ready(
    dispatch_run_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> DispatchRunDetail:
    try:
        begin_write_transaction(db)

        run = get_run_or_404(
            dispatch_run_id,
            db,
            lock=True,
        )

        if run.status != "optimized":
            raise HTTPException(
                409,
                detail="Only optimized dispatch runs can be marked ready.",
            )

        validate_route_for_execution(run, db)

        run.status = "ready"

        audit_dispatch_event(
            db,
            request,
            current_user,
            action="dispatch_run.ready",
            resource_type="dispatch_run",
            resource_id=run.id,
            details={"status": run.status},
        )

        db.commit()
        db.refresh(run)

        return build_dispatch_run_detail(run, db)

    except HTTPException:
        db.rollback()
        raise

    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            409,
            detail="The dispatch run could not be marked ready.",
        ) from exc


@router.post(
    "/{dispatch_run_id}/start",
    response_model=DispatchRunDetail,
)
def start_dispatch_run(
    dispatch_run_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> DispatchRunDetail:
    try:
        begin_write_transaction(db)

        run = get_run_or_404(
            dispatch_run_id,
            db,
            lock=True,
        )

        if run.status != "ready":
            raise HTTPException(
                409,
                detail="Only ready dispatch runs can be started.",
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
                detail="The dispatch vehicle is no longer active.",
            )

        validate_route_for_execution(run, db)

        run.status = "in_progress"

        audit_dispatch_event(
            db,
            request,
            current_user,
            action="dispatch_run.started",
            resource_type="dispatch_run",
            resource_id=run.id,
            details={"status": run.status},
        )

        db.commit()
        db.refresh(run)

        return build_dispatch_run_detail(run, db)

    except HTTPException:
        db.rollback()
        raise

    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            409,
            detail="The dispatch run could not be started.",
        ) from exc


@router.post(
    "/{dispatch_run_id}/stops/{stop_id}/arrive",
    response_model=DispatchRunDetail,
)
def arrive_at_route_stop(
    dispatch_run_id: int,
    stop_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> DispatchRunDetail:
    try:
        begin_write_transaction(db)

        run = get_run_or_404(
            dispatch_run_id,
            db,
            lock=True,
        )

        if run.status != "in_progress":
            raise HTTPException(
                409,
                detail="Route stops can only be reached while the dispatch is in progress.",
            )

        stop = get_stop_or_404(
            stop_id,
            dispatch_run_id,
            db,
            lock=True,
        )

        if stop.status != "pending":
            raise HTTPException(
                409,
                detail="Only pending route stops can be marked arrived.",
            )

        stops = get_executable_stops(run.id, db)
        validate_next_stop(stop, stops)

        stop.status = "arrived"
        stop.arrived_at = datetime.now(timezone.utc)

        audit_dispatch_event(
            db,
            request,
            current_user,
            action="route_stop.arrived",
            resource_type="route_stop",
            resource_id=stop.id,
            details={
                "dispatch_run_id": run.id,
                "assignment_id": stop.assignment_id,
                "stop_type": stop.stop_type,
                "status": stop.status,
            },
        )

        db.commit()
        db.refresh(run)

        return build_dispatch_run_detail(run, db)

    except HTTPException:
        db.rollback()
        raise

    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            409,
            detail="The route stop arrival could not be recorded.",
        ) from exc


@router.post(
    "/{dispatch_run_id}/stops/{stop_id}/complete",
    response_model=DispatchRunDetail,
)
def complete_route_stop(
    dispatch_run_id: int,
    stop_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> DispatchRunDetail:
    try:
        begin_write_transaction(db)

        run = get_run_or_404(
            dispatch_run_id,
            db,
            lock=True,
        )

        if run.status != "in_progress":
            raise HTTPException(
                409,
                detail="Route stops can only be completed while the dispatch is in progress.",
            )

        stop = get_stop_or_404(
            stop_id,
            dispatch_run_id,
            db,
            lock=True,
        )

        if stop.status != "arrived":
            raise HTTPException(
                409,
                detail="A route stop must be marked arrived before it can be completed.",
            )

        stops = get_executable_stops(run.id, db)
        validate_next_stop(stop, stops)

        assignment_query = select(DeliveryAssignment).where(
            DeliveryAssignment.id == stop.assignment_id,
            DeliveryAssignment.dispatch_run_id == run.id,
        )

        if db.get_bind().dialect.name != "sqlite":
            assignment_query = assignment_query.with_for_update()

        assignment = db.scalar(assignment_query)

        if assignment is None:
            raise HTTPException(
                409,
                detail="The route stop has no matching delivery assignment.",
            )

        if assignment.status == "cancelled":
            raise HTTPException(
                409,
                detail="A cancelled assignment cannot be executed.",
            )

        delivery_query = select(Delivery).where(
            Delivery.id == assignment.delivery_id
        )

        if db.get_bind().dialect.name != "sqlite":
            delivery_query = delivery_query.with_for_update()

        delivery = db.scalar(delivery_query)

        if delivery is None:
            raise HTTPException(
                409,
                detail="The assigned delivery no longer exists.",
            )

        previous_assignment_status = assignment.status
        previous_delivery_status = delivery.status

        if stop.stop_type == "pickup":
            if assignment.status != "assigned":
                raise HTTPException(
                    409,
                    detail="The pickup assignment is not in assigned status.",
                )

            if delivery.status != "pending":
                raise HTTPException(
                    409,
                    detail="The delivery must be pending when its pickup is completed.",
                )

            assignment.status = "in_progress"
            delivery.status = "in_transit"

        elif stop.stop_type == "delivery":
            pickup_stop = db.scalar(
                select(RouteStop).where(
                    RouteStop.assignment_id == assignment.id,
                    RouteStop.dispatch_run_id == run.id,
                    RouteStop.stop_type == "pickup",
                )
            )

            if pickup_stop is None or pickup_stop.status != "completed":
                raise HTTPException(
                    409,
                    detail="The pickup must be completed before its delivery stop.",
                )

            if assignment.status != "in_progress":
                raise HTTPException(
                    409,
                    detail="The delivery assignment is not in progress.",
                )

            if delivery.status != "in_transit":
                raise HTTPException(
                    409,
                    detail="The delivery must be in transit before delivery completion.",
                )

            assignment.status = "completed"
            delivery.status = "delivered"

        else:
            raise HTTPException(
                409,
                detail="Unsupported route stop type.",
            )

        stop.status = "completed"
        stop.completed_at = datetime.now(timezone.utc)

        db.flush()

        all_stops_completed = all(
            item.status == "completed"
            for item in stops
        )

        if all_stops_completed:
            assignments = db.scalars(
                select(DeliveryAssignment).where(
                    DeliveryAssignment.dispatch_run_id == run.id,
                    DeliveryAssignment.status != "cancelled",
                )
            ).all()

            if any(item.status != "completed" for item in assignments):
                raise HTTPException(
                    409,
                    detail="The dispatch has unfinished delivery assignments.",
                )

            run.status = "completed"

        audit_dispatch_event(
            db,
            request,
            current_user,
            action="route_stop.completed",
            resource_type="route_stop",
            resource_id=stop.id,
            details={
                "dispatch_run_id": run.id,
                "assignment_id": assignment.id,
                "delivery_id": delivery.id,
                "stop_type": stop.stop_type,
                "previous_assignment_status": previous_assignment_status,
                "assignment_status": assignment.status,
                "previous_delivery_status": previous_delivery_status,
                "delivery_status": delivery.status,
                "dispatch_run_status": run.status,
            },
        )

        if run.status == "completed":
            audit_dispatch_event(
                db,
                request,
                current_user,
                action="dispatch_run.completed",
                resource_type="dispatch_run",
                resource_id=run.id,
                details={
                    "completed_assignment_count": len(assignments),
                    "status": run.status,
                },
            )

        db.commit()
        db.refresh(run)

        return build_dispatch_run_detail(run, db)

    except HTTPException:
        db.rollback()
        raise

    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            409,
            detail="The route stop completion conflicts with a database constraint.",
        ) from exc
