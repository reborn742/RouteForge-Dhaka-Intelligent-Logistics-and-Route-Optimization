
from datetime import datetime, timezone

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class DispatchRun(Base):
    __tablename__ = "dispatch_runs"

    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'optimized', 'ready', "
            "'in_progress', 'completed', 'cancelled')",
            name="ck_dispatch_runs_valid_status",
        ),
        CheckConstraint(
            "start_latitude BETWEEN -90 AND 90",
            name="ck_dispatch_runs_start_latitude",
        ),
        CheckConstraint(
            "start_longitude BETWEEN -180 AND 180",
            name="ck_dispatch_runs_start_longitude",
        ),
        CheckConstraint(
            "(end_latitude IS NULL AND end_longitude IS NULL) OR "
            "(end_latitude IS NOT NULL AND end_longitude IS NOT NULL)",
            name="ck_dispatch_runs_complete_end_location",
        ),
        CheckConstraint(
            "end_latitude IS NULL OR end_latitude BETWEEN -90 AND 90",
            name="ck_dispatch_runs_end_latitude",
        ),
        CheckConstraint(
            "end_longitude IS NULL OR end_longitude BETWEEN -180 AND 180",
            name="ck_dispatch_runs_end_longitude",
        ),
        CheckConstraint(
            "total_distance_m IS NULL OR total_distance_m >= 0",
            name="ck_dispatch_runs_nonnegative_distance",
        ),
        CheckConstraint(
            "estimated_duration_s IS NULL OR estimated_duration_s >= 0",
            name="ck_dispatch_runs_nonnegative_duration",
        ),
        Index("ix_dispatch_runs_vehicle_status", "vehicle_id", "status"),
        Index(
            "uq_dispatch_runs_active_vehicle",
            "vehicle_id",
            unique=True,
            sqlite_where=text("status IN ('ready', 'in_progress')"),
            postgresql_where=text("status IN ('ready', 'in_progress')"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    vehicle_id: Mapped[int] = mapped_column(
        ForeignKey("vehicles.id", ondelete="RESTRICT"),
        nullable=False,
    )

    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="draft",
    )

    start_latitude: Mapped[float] = mapped_column(nullable=False)
    start_longitude: Mapped[float] = mapped_column(nullable=False)

    end_latitude: Mapped[float | None] = mapped_column(nullable=True)
    end_longitude: Mapped[float | None] = mapped_column(nullable=True)

    planned_start_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    total_distance_m: Mapped[float | None] = mapped_column(nullable=True)
    estimated_duration_s: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    optimization_algorithm: Mapped[str | None] = mapped_column(
        String(40),
        nullable=True,
    )

    optimized_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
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
