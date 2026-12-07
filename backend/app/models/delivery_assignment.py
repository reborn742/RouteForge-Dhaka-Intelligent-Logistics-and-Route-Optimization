
from datetime import datetime, timezone

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class DeliveryAssignment(Base):
    __tablename__ = "delivery_assignments"

    __table_args__ = (
        CheckConstraint(
            "status IN ('assigned', 'in_progress', 'completed', 'cancelled')",
            name="ck_delivery_assignments_valid_status",
        ),
        UniqueConstraint(
            "id",
            "dispatch_run_id",
            name="uq_delivery_assignments_id_run",
        ),
        Index(
            "uq_delivery_assignments_active_delivery",
            "delivery_id",
            unique=True,
            sqlite_where=text("status IN ('assigned', 'in_progress')"),
            postgresql_where=text("status IN ('assigned', 'in_progress')"),
        ),
        Index(
            "uq_delivery_assignments_active_run_delivery",
            "dispatch_run_id",
            "delivery_id",
            unique=True,
            sqlite_where=text("status IN ('assigned', 'in_progress')"),
            postgresql_where=text("status IN ('assigned', 'in_progress')"),
        ),
        Index(
            "ix_delivery_assignments_run_status",
            "dispatch_run_id",
            "status",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    dispatch_run_id: Mapped[int] = mapped_column(
        ForeignKey("dispatch_runs.id", ondelete="RESTRICT"),
        nullable=False,
    )

    delivery_id: Mapped[int] = mapped_column(
        ForeignKey("deliveries.id", ondelete="RESTRICT"),
        nullable=False,
    )

    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="assigned",
    )

    assigned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )
