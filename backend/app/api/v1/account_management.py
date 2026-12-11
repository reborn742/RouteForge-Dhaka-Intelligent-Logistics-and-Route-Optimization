
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.dispatch import DispatchRun
from app.models.operator_vehicle_assignment import OperatorVehicleAssignment


ACTIVE_DISPATCH_STATUSES = ("ready", "in_progress")


def operator_has_active_dispatch(
    user_id: int,
    db: Session,
) -> bool:
    statement = (
        select(DispatchRun.id)
        .join(
            OperatorVehicleAssignment,
            OperatorVehicleAssignment.vehicle_id == DispatchRun.vehicle_id,
        )
        .where(
            OperatorVehicleAssignment.user_id == user_id,
            OperatorVehicleAssignment.revoked_at.is_(None),
            DispatchRun.status.in_(ACTIVE_DISPATCH_STATUSES),
        )
        .limit(1)
    )

    return db.scalar(statement) is not None


def vehicle_has_active_dispatch(
    vehicle_id: int,
    db: Session,
) -> bool:
    statement = (
        select(DispatchRun.id)
        .where(
            DispatchRun.vehicle_id == vehicle_id,
            DispatchRun.status.in_(ACTIVE_DISPATCH_STATUSES),
        )
        .limit(1)
    )

    return db.scalar(statement) is not None
