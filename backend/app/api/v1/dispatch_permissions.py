from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.dependencies import get_current_user
from app.db.session import get_db
from app.models.dispatch import DispatchRun
from app.models.operator_vehicle_assignment import OperatorVehicleAssignment
from app.models.user import User


ADMIN_ROLES = {"admin", "dispatcher"}
READ_ROLES = {"admin", "dispatcher", "viewer", "operator"}


def get_operator_vehicle_ids(
    user_id: int,
    db: Session,
) -> list[int]:
    """Return vehicle IDs currently assigned to an operator."""

    return list(
        db.scalars(
            select(OperatorVehicleAssignment.vehicle_id).where(
                OperatorVehicleAssignment.user_id == user_id,
                OperatorVehicleAssignment.revoked_at.is_(None),
            )
        ).all()
    )


def authorize_dispatch_request(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> None:
    """Enforce role-based access to dispatch operations."""

    method = request.method.upper()
    dispatch_run_id = request.path_params.get("dispatch_run_id")

    # Collection endpoints: create and list.
    if dispatch_run_id is None:
        if method == "POST" and current_user.role in ADMIN_ROLES:
            return

        if method == "GET" and current_user.role in READ_ROLES:
            return

        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to access this dispatch operation.",
        )

    run = db.get(DispatchRun, int(dispatch_run_id))

    if run is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Dispatch run not found.",
        )

    # Stop execution is exclusively an operator action.
    # This check must happen before the admin/dispatcher permission.
    is_execution_action = (
        method == "POST"
        and "stop_id" in request.path_params
        and request.url.path.endswith(("/arrive", "/complete"))
    )

    if is_execution_action and current_user.role != "operator":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only assigned operators can execute route stops.",
        )

    # Administrators and dispatchers can manage dispatch runs,
    # but cannot execute route stops.
    if current_user.role in ADMIN_ROLES:
        return

    # Viewers can inspect dispatch runs but cannot modify them.
    if method == "GET" and current_user.role == "viewer":
        return

    # Operators can only inspect and execute runs assigned to
    # vehicles that are currently assigned to their accounts.
    if current_user.role == "operator":
        is_read_action = method == "GET"

        if not (is_execution_action or is_read_action):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Operators cannot manage dispatch runs.",
            )

        assignment_exists = db.scalar(
            select(OperatorVehicleAssignment.id)
            .where(
                OperatorVehicleAssignment.user_id == current_user.id,
                OperatorVehicleAssignment.vehicle_id == run.vehicle_id,
                OperatorVehicleAssignment.revoked_at.is_(None),
            )
            .limit(1)
        )

        if assignment_exists is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This dispatch run is not assigned to your vehicle.",
            )

        return

    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="You do not have permission to access this dispatch operation.",
    )