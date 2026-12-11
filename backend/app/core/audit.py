
from typing import Any

from sqlalchemy.orm import Session

from app.models.audit_log import AuditLog
from app.models.user import User


def record_audit_event(
    db: Session,
    *,
    actor: User | None,
    action: str,
    resource_type: str,
    resource_id: int | str | None = None,
    request_id: str | None = None,
    details: dict[str, Any] | None = None,
) -> AuditLog:
    """Add an audit event to the current transaction.

    This function deliberately does not commit. The caller must commit
    the business operation and audit event in the same transaction.
    """

    entry = AuditLog(
        actor_user_id=actor.id if actor is not None else None,
        actor_role=actor.role if actor is not None else None,
        action=action,
        resource_type=resource_type,
        resource_id=(
            str(resource_id) if resource_id is not None else None
        ),
        request_id=request_id,
        details=details,
    )

    db.add(entry)
    db.flush()

    return entry
