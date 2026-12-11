from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.v1.account_management import operator_has_active_dispatch
from app.api.v1.dependencies import require_roles
from app.core.audit import record_audit_event
from app.core.security import get_password_hash
from app.db.session import get_db
from app.models.operator_vehicle_assignment import OperatorVehicleAssignment
from app.models.user import User
from app.schemas.users import (
    PasswordReset,
    UserCreate,
    UserRead,
    UserUpdate,
)


router = APIRouter(
    prefix="/users",
    tags=["User Management"],
    dependencies=[Depends(require_roles("admin"))],
)


def _request_id(request: Request) -> str | None:
    return getattr(request.state, "request_id", None)


@router.post(
    "",
    response_model=UserRead,
    status_code=status.HTTP_201_CREATED,
)
def create_user(
    payload: UserCreate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin")),
) -> User:
    user = User(
        email=payload.email,
        full_name=payload.full_name,
        password_hash=get_password_hash(payload.password),
        role=payload.role,
        is_active=True,
        token_version=0,
    )

    db.add(user)

    try:
        db.flush()
        record_audit_event(
            db,
            actor=current_user,
            action="user.created",
            resource_type="user",
            resource_id=user.id,
            request_id=_request_id(request),
            details={
                "role": user.role,
                "is_active": user.is_active,
            },
        )
        db.commit()
        db.refresh(user)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email address already exists.",
        ) from exc

    return user


@router.get("", response_model=list[UserRead])
def list_users(
    role: str | None = Query(default=None),
    active: bool | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> list[User]:
    query = select(User)

    if role is not None:
        allowed_roles = {"admin", "dispatcher", "operator", "viewer"}

        if role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Invalid user role.",
            )

        query = query.where(User.role == role)

    if active is not None:
        query = query.where(User.is_active.is_(active))

    query = query.order_by(User.id).offset(offset).limit(limit)

    return list(db.scalars(query).all())


@router.get("/{user_id}", response_model=UserRead)
def get_user(
    user_id: int,
    db: Session = Depends(get_db),
) -> User:
    user = db.get(User, user_id)

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found.",
        )

    return user


@router.patch("/{user_id}", response_model=UserRead)
def update_user(
    user_id: int,
    payload: UserUpdate,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin")),
) -> User:
    user = db.get(User, user_id)

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found.",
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
            detail="User fields cannot be null.",
        )

    previous_role = user.role
    previous_active = user.is_active
    new_role = updates.get("role", user.role)
    new_active = updates.get("is_active", user.is_active)

    if (
        user.role == "admin"
        and user.is_active
        and (new_role != "admin" or new_active is False)
    ):
        active_admin_count = db.scalar(
            select(func.count())
            .select_from(User)
            .where(
                User.role == "admin",
                User.is_active.is_(True),
            )
        )

        if active_admin_count <= 1:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The last active administrator cannot be demoted or deactivated.",
            )

    operator_access_will_be_removed = (
        user.role == "operator"
        and user.is_active
        and (new_role != "operator" or new_active is False)
    )

    revoked_assignment_ids: list[int] = []

    if operator_access_will_be_removed:
        if operator_has_active_dispatch(user.id, db):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "This operator has an active dispatch run. "
                    "Complete or cancel the run before changing the operator's role or active status."
                ),
            )

        active_assignments = db.scalars(
            select(OperatorVehicleAssignment).where(
                OperatorVehicleAssignment.user_id == user.id,
                OperatorVehicleAssignment.revoked_at.is_(None),
            )
        ).all()

        revocation_time = datetime.now(timezone.utc)

        for assignment in active_assignments:
            assignment.revoked_at = revocation_time
            revoked_assignment_ids.append(assignment.id)

    security_relevant_change = (
        new_role != user.role
        or new_active != user.is_active
    )

    for field, value in updates.items():
        setattr(user, field, value)

    if security_relevant_change:
        user.token_version += 1

    try:
        db.flush()

        for assignment_id in revoked_assignment_ids:
            assignment = db.get(
                OperatorVehicleAssignment,
                assignment_id,
            )
            if assignment is not None:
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
                        "reason": "operator_access_removed",
                    },
                )

        record_audit_event(
            db,
            actor=current_user,
            action="user.updated",
            resource_type="user",
            resource_id=user.id,
            request_id=_request_id(request),
            details={
                "changed_fields": sorted(updates.keys()),
                "previous_role": previous_role,
                "new_role": user.role,
                "previous_is_active": previous_active,
                "new_is_active": user.is_active,
                "token_version_incremented": security_relevant_change,
                "revoked_assignment_count": len(revoked_assignment_ids),
            },
        )

        db.commit()
        db.refresh(user)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The account update conflicts with an existing user.",
        ) from exc

    return user


@router.post("/{user_id}/password", status_code=status.HTTP_204_NO_CONTENT)
def reset_user_password(
    user_id: int,
    payload: PasswordReset,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin")),
) -> None:
    user = db.get(User, user_id)

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found.",
        )

    user.password_hash = get_password_hash(payload.new_password)
    user.token_version += 1

    record_audit_event(
        db,
        actor=current_user,
        action="user.password_reset",
        resource_type="user",
        resource_id=user.id,
        request_id=_request_id(request),
        details={
            "token_version_incremented": True,
        },
    )

    db.commit()
