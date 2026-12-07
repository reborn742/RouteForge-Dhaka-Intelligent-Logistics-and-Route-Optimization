
from datetime import datetime, timezone

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class RouteStop(Base):
    __tablename__ = "route_stops"

    __table_args__ = (
        ForeignKeyConstraint(
            ["assignment_id", "dispatch_run_id"],
            [
                "delivery_assignments.id",
                "delivery_assignments.dispatch_run_id",
            ],
            ondelete="RESTRICT",
            name="fk_route_stops_assignment_run",
        ),
        CheckConstraint(
            "stop_type IN ('pickup', 'delivery')",
            name="ck_route_stops_valid_type",
        ),
        CheckConstraint(
            "status IN ('pending', 'arrived', 'completed', "
            "'skipped', 'cancelled')",
            name="ck_route_stops_valid_status",
        ),
        CheckConstraint(
            "latitude BETWEEN -90 AND 90",
            name="ck_route_stops_latitude",
        ),
        CheckConstraint(
            "longitude BETWEEN -180 AND 180",
            name="ck_route_stops_longitude",
        ),
        CheckConstraint(
            "sequence IS NULL OR sequence > 0",
            name="ck_route_stops_positive_sequence",
        ),
        UniqueConstraint(
            "assignment_id",
            "stop_type",
            name="uq_route_stops_assignment_type",
        ),
        Index(
            "uq_route_stops_run_sequence",
            "dispatch_run_id",
            "sequence",
            unique=True,
            sqlite_where=text("sequence IS NOT NULL"),
            postgresql_where=text("sequence IS NOT NULL"),
        ),
        Index(
            "ix_route_stops_run_status",
            "dispatch_run_id",
            "status",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    dispatch_run_id: Mapped[int] = mapped_column(
        ForeignKey("dispatch_runs.id", ondelete="RESTRICT"),
        nullable=False,
    )

    assignment_id: Mapped[int] = mapped_column(nullable=False)

    stop_type: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )

    sequence: Mapped[int | None] = mapped_column(nullable=True)

    address: Mapped[str] = mapped_column(
        String(500),
        nullable=False,
    )

    latitude: Mapped[float] = mapped_column(nullable=False)
    longitude: Mapped[float] = mapped_column(nullable=False)

    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="pending",
    )

    arrived_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )
