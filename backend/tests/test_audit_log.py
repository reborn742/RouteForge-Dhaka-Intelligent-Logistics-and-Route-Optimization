
from sqlalchemy import select

from app.core.audit import record_audit_event
from app.models.audit_log import AuditLog


def test_audit_event_is_persisted_with_actor_and_details(
    testing_session_local,
    test_admin,
):
    with testing_session_local() as db:
        entry = record_audit_event(
            db,
            actor=test_admin,
            action="delivery.created",
            resource_type="delivery",
            resource_id=42,
            request_id="request-test-001",
            details={
                "reference": "RF-AUDIT-001",
                "priority": 3,
            },
        )

        entry_id = entry.id

        db.commit()

    with testing_session_local() as db:
        persisted = db.get(AuditLog, entry_id)

        assert persisted is not None
        assert persisted.actor_user_id == test_admin.id
        assert persisted.actor_role == "admin"
        assert persisted.action == "delivery.created"
        assert persisted.resource_type == "delivery"
        assert persisted.resource_id == "42"
        assert persisted.request_id == "request-test-001"
        assert persisted.details == {
            "reference": "RF-AUDIT-001",
            "priority": 3,
        }
        assert persisted.created_at is not None


def test_audit_event_supports_anonymous_actor(
    testing_session_local,
):
    with testing_session_local() as db:
        entry = record_audit_event(
            db,
            actor=None,
            action="system.backup_completed",
            resource_type="database_backup",
            resource_id="backup-001",
            details={"result": "success"},
        )

        entry_id = entry.id
        db.commit()

    with testing_session_local() as db:
        persisted = db.get(AuditLog, entry_id)

        assert persisted is not None
        assert persisted.actor_user_id is None
        assert persisted.actor_role is None
        assert persisted.action == "system.backup_completed"
        assert persisted.resource_type == "database_backup"
        assert persisted.resource_id == "backup-001"
        assert persisted.details == {"result": "success"}


def test_audit_event_is_rolled_back_with_business_transaction(
    testing_session_local,
    test_admin,
):
    with testing_session_local() as db:
        entry = record_audit_event(
            db,
            actor=test_admin,
            action="delivery.created",
            resource_type="delivery",
            resource_id=99,
        )

        entry_id = entry.id

        assert db.get(AuditLog, entry_id) is not None

        db.rollback()

    with testing_session_local() as db:
        persisted = db.scalar(
            select(AuditLog).where(AuditLog.id == entry_id)
        )

        assert persisted is None
