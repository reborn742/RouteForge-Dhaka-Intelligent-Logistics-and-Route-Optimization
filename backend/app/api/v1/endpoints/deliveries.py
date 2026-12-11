
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.v1.dependencies import require_roles
from app.core.audit import record_audit_event
from app.db.session import get_db
from app.models.delivery import Delivery
from app.models.delivery_assignment import DeliveryAssignment
from app.models.user import User
from app.schemas.delivery import (
    DeliveryCreate,
    DeliveryRead,
    DeliveryStatusUpdate,
    DeliveryUpdate,
)


router = APIRouter(prefix="/deliveries", tags=["Deliveries"])

ALLOWED_STATUSES = {
    "pending",
    "in_transit",
    "delivered",
    "cancelled",
}

STATUS_TRANSITIONS = {
    "pending": {"in_transit", "cancelled"},
    "in_transit": {"delivered"},
    "delivered": set(),
    "cancelled": set(),
}

ACTIVE_ASSIGNMENT_STATUSES = ("assigned", "in_progress")


def get_delivery_or_404(
    delivery_id: int,
    db: Session,
) -> Delivery:
    delivery = db.get(Delivery, delivery_id)

    if delivery is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Delivery not found.",
        )

    return delivery


def has_active_assignment(
    delivery_id: int,
    db: Session,
) -> bool:
    assignment_id = db.scalar(
        select(DeliveryAssignment.id)
        .where(
            DeliveryAssignment.delivery_id == delivery_id,
            DeliveryAssignment.status.in_(ACTIVE_ASSIGNMENT_STATUSES),
        )
        .limit(1)
    )

    return assignment_id is not None


def get_request_id(request: Request) -> str | None:
    return getattr(request.state, "request_id", None)


@router.post(
    "",
    response_model=DeliveryRead,
    status_code=status.HTTP_201_CREATED,
)
def create_delivery(
    payload: DeliveryCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(
        require_roles("admin", "dispatcher")
    ),
) -> Delivery:
    delivery = Delivery(**payload.model_dump())
    db.add(delivery)

    try:
        db.flush()

        record_audit_event(
            db,
            actor=current_user,
            action="delivery.created",
            resource_type="delivery",
            resource_id=delivery.id,
            request_id=get_request_id(request),
            details={
                "status": delivery.status,
                "priority": delivery.priority,
            },
        )

        db.commit()
        db.refresh(delivery)

    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A delivery with this reference code already exists.",
        ) from exc

    return delivery


@router.get("", response_model=list[DeliveryRead])
def list_deliveries(
    delivery_status: str | None = Query(default=None, alias="status"),
    priority: int | None = Query(default=None, ge=1, le=5),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(
        require_roles("admin", "dispatcher", "viewer")
    ),
) -> list[Delivery]:
    query = select(Delivery)

    if delivery_status is not None:
        if delivery_status not in ALLOWED_STATUSES:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Invalid delivery status.",
            )
        query = query.where(Delivery.status == delivery_status)

    if priority is not None:
        query = query.where(Delivery.priority == priority)

    query = (
        query.order_by(Delivery.created_at.desc(), Delivery.id.desc())
        .offset(offset)
        .limit(limit)
    )

    return list(db.scalars(query).all())


@router.get("/{delivery_id}", response_model=DeliveryRead)
def get_delivery(
    delivery_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(
        require_roles("admin", "dispatcher", "viewer")
    ),
) -> Delivery:
    return get_delivery_or_404(delivery_id, db)


@router.patch("/{delivery_id}", response_model=DeliveryRead)
def update_delivery(
    delivery_id: int,
    payload: DeliveryUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(
        require_roles("admin", "dispatcher")
    ),
) -> Delivery:
    delivery = get_delivery_or_404(delivery_id, db)

    if delivery.status != "pending":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only pending deliveries can be edited.",
        )

    if has_active_assignment(delivery.id, db):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "A delivery with an active dispatch assignment "
                "cannot be edited. Cancel its assignment first."
            ),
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
            detail="Delivery fields cannot be null.",
        )

    effective_start = updates.get(
        "delivery_window_start",
        delivery.delivery_window_start,
    )
    effective_end = updates.get(
        "delivery_window_end",
        delivery.delivery_window_end,
    )

    if (
        effective_start is not None
        and effective_end is not None
        and effective_end < effective_start
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Delivery window end must be at or after its start.",
        )

    changed_fields = sorted(
        field
        for field, value in updates.items()
        if getattr(delivery, field) != value
    )

    for field, value in updates.items():
        setattr(delivery, field, value)

    try:
        record_audit_event(
            db,
            actor=current_user,
            action="delivery.updated",
            resource_type="delivery",
            resource_id=delivery.id,
            request_id=get_request_id(request),
            details={
                "changed_fields": changed_fields,
            },
        )

        db.commit()
        db.refresh(delivery)

    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The update conflicts with a database constraint.",
        ) from exc

    return delivery


@router.patch(
    "/{delivery_id}/status",
    response_model=DeliveryRead,
)
def update_delivery_status(
    delivery_id: int,
    payload: DeliveryStatusUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(
        require_roles("admin", "dispatcher")
    ),
) -> Delivery:
    delivery = get_delivery_or_404(delivery_id, db)

    if has_active_assignment(delivery.id, db):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Delivery status is controlled by its active dispatch "
                "assignment and must be changed through route execution."
            ),
        )

    previous_status = delivery.status
    allowed_next = STATUS_TRANSITIONS[previous_status]

    if payload.status not in allowed_next:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Cannot change delivery status from "
                f"'{previous_status}' to '{payload.status}'."
            ),
        )

    delivery.status = payload.status

    try:
        record_audit_event(
            db,
            actor=current_user,
            action="delivery.status_changed",
            resource_type="delivery",
            resource_id=delivery.id,
            request_id=get_request_id(request),
            details={
                "previous_status": previous_status,
                "new_status": delivery.status,
            },
        )

        db.commit()
        db.refresh(delivery)

    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "The delivery status update conflicts with "
                "a database constraint."
            ),
        ) from exc

    return delivery
