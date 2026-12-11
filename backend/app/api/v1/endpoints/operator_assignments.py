from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.v1.account_management import vehicle_has_active_dispatch
from app.api.v1.dependencies import require_roles
from app.core.audit import record_audit_event
from app.db.session import get_db
from app.models.fleet import Vehicle
from app.models.operator_vehicle_assignment import OperatorVehicleAssignment
from app.models.user import User
from app.schemas.operator_assignment import (
    OperatorAssignmentCreate,
    OperatorAssignmentRead,
)


router = APIRouter(
    prefix="/operator-assignments",
    tags=["Operator Assignments"],
    dependencies=[Depends(require_roles("admin"))],
)


def _request_id(request: Request) -> str | None:
    return getattr(request.state, "request_id", None)


@router.post(
    "",
    response_model=OperatorAssignmentRead,
    status_code=status.HTTP_201_CREATED,
)
def create_operator_assignment(
    payload: OperatorAssignmentCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin")),
) -> OperatorVehicleAssignment:
    operator = db.get(User, payload.user_id)

    if operator is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Operator account not found.",
        )

    if operator.role != "operator" or not operator.is_active:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="The selected user must be an active operator.",
        )

    vehicle = db.get(Vehicle, payload.vehicle_id)

    if vehicle is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Vehicle not found.",
        )

    if vehicle.status != "active":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only active vehicles can be assigned to operators.",
        )

    existing_assignment = db.scalar(
        select(OperatorVehicleAssignment)
        .where(
            OperatorVehicleAssignment.vehicle_id == payload.vehicle_id,
            OperatorVehicleAssignment.revoked_at.is_(None),
        )
        .limit(1)
    )

    if existing_assignment is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This vehicle already has an active operator assignment.",
        )

    if vehicle_has_active_dispatch(payload.vehicle_id, db):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "This vehicle has an active dispatch run. "
                "Complete or cancel the run before assigning an operator."
            ),
        )

    assignment = OperatorVehicleAssignment(
        user_id=payload.user_id,
        vehicle_id=payload.vehicle_id,
    )
    db.add(assignment)

    try:
        db.flush()
        record_audit_event(
            db,
            actor=current_user,
            action="operator_assignment.created",
            resource_type="operator_assignment",
            resource_id=assignment.id,
            request_id=_request_id(request),
            details={
                "user_id": assignment.user_id,
                "vehicle_id": assignment.vehicle_id,
            },
        )
        db.commit()
        db.refresh(assignment)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An active assignment already exists for this operator and vehicle.",
        ) from exc

    return assignment


@router.get("", response_model=list[OperatorAssignmentRead])
def list_operator_assignments(
    user_id: int | None = Query(default=None, gt=0),
    vehicle_id: int | None = Query(default=None, gt=0),
    include_revoked: bool = False,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> list[OperatorVehicleAssignment]:
    query = select(OperatorVehicleAssignment)

    if user_id is not None:
        query = query.where(
            OperatorVehicleAssignment.user_id == user_id
        )

    if vehicle_id is not None:
        query = query.where(
            OperatorVehicleAssignment.vehicle_id == vehicle_id
        )

    if not include_revoked:
        query = query.where(
            OperatorVehicleAssignment.revoked_at.is_(None)
        )

    query = (
        query.order_by(OperatorVehicleAssignment.id.desc())
        .offset(offset)
        .limit(limit)
    )

    return list(db.scalars(query).all())


@router.post(
    "/{assignment_id}/revoke",
    response_model=OperatorAssignmentRead,
)
def revoke_operator_assignment(
    assignment_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin")),
) -> OperatorVehicleAssignment:
    assignment = db.get(OperatorVehicleAssignment, assignment_id)

    if assignment is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Operator assignment not found.",
        )

    if assignment.revoked_at is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This operator assignment has already been revoked.",
        )

    if vehicle_has_active_dispatch(assignment.vehicle_id, db):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "The assigned vehicle has an active dispatch run. "
                "Complete or cancel the run before revoking its operator assignment."
            ),
        )

    assignment.revoked_at = datetime.now(timezone.utc)

    record_audit_event(
        db,
        actor=current_user,
        action="operator_assignment.revoked",
        resource_type="operator_assignment",
        resource_id=assignment.id,
        request_id=_request_id(request),
        details={
            "user_id": assignment.user_id,
            "vehicle_id": assignment.vehicle_id,
        },
    )

    db.commit()
    db.refresh(assignment)

    return assignment
