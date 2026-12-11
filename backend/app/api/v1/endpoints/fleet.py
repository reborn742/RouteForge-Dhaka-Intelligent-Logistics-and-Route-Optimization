from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.v1.dependencies import require_roles
from app.core.audit import record_audit_event
from app.db.session import get_db
from app.models.fleet import Vehicle
from app.models.user import User
from app.schemas.fleet import VehicleCreate, VehicleRead, VehicleUpdate


router = APIRouter(prefix="/fleet/vehicles", tags=["Fleet"])


def _request_id(request: Request) -> str | None:
    return getattr(request.state, "request_id", None)


@router.post(
    "",
    response_model=VehicleRead,
    status_code=status.HTTP_201_CREATED,
)
def create_vehicle(
    payload: VehicleCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin", "dispatcher")),
) -> Vehicle:
    vehicle = Vehicle(**payload.model_dump())
    db.add(vehicle)

    try:
        db.flush()
        record_audit_event(
            db,
            actor=current_user,
            action="vehicle.created",
            resource_type="vehicle",
            resource_id=vehicle.id,
            request_id=_request_id(request),
            details={
                "vehicle_type": vehicle.vehicle_type,
                "payload_capacity_kg": vehicle.payload_capacity_kg,
                "status": vehicle.status,
            },
        )
        db.commit()
        db.refresh(vehicle)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A vehicle with this registration number already exists.",
        ) from exc

    return vehicle


@router.get("", response_model=list[VehicleRead])
def list_vehicles(
    vehicle_status: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(
        require_roles("admin", "dispatcher", "viewer")
    ),
) -> list[Vehicle]:
    query = select(Vehicle)

    if vehicle_status is not None:
        allowed = {"active", "inactive", "maintenance", "retired"}
        if vehicle_status not in allowed:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Invalid vehicle status.",
            )
        query = query.where(Vehicle.status == vehicle_status)

    query = query.order_by(Vehicle.id).offset(offset).limit(limit)
    return list(db.scalars(query).all())


@router.get("/{vehicle_id}", response_model=VehicleRead)
def get_vehicle(
    vehicle_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(
        require_roles("admin", "dispatcher", "viewer")
    ),
) -> Vehicle:
    vehicle = db.get(Vehicle, vehicle_id)

    if vehicle is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Vehicle not found.",
        )

    return vehicle


@router.patch("/{vehicle_id}", response_model=VehicleRead)
def update_vehicle(
    vehicle_id: int,
    payload: VehicleUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin", "dispatcher")),
) -> Vehicle:
    vehicle = db.get(Vehicle, vehicle_id)

    if vehicle is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Vehicle not found.",
        )

    updates = payload.model_dump(exclude_unset=True)

    if not updates:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="At least one field must be supplied.",
        )

    if any(value is None for value in updates.values()):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Vehicle fields cannot be null.",
        )

    for field, value in updates.items():
        setattr(vehicle, field, value)

    try:
        db.flush()
        record_audit_event(
            db,
            actor=current_user,
            action="vehicle.updated",
            resource_type="vehicle",
            resource_id=vehicle.id,
            request_id=_request_id(request),
            details={
                "changed_fields": sorted(updates.keys()),
                "status": vehicle.status,
            },
        )
        db.commit()
        db.refresh(vehicle)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The update conflicts with an existing vehicle record.",
        ) from exc

    return vehicle