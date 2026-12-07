from datetime import datetime, timezone

from sqlalchemy import CheckConstraint, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Vehicle(Base):
    __tablename__ = "vehicles"

    __table_args__ = (
        CheckConstraint(
            "payload_capacity_kg > 0",
            name="ck_vehicles_positive_payload_capacity",
        ),
        CheckConstraint(
            "status IN ('active', 'inactive', 'maintenance', 'retired')",
            name="ck_vehicles_valid_status",
        ),
        Index("ix_vehicles_status", "status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    registration_number: Mapped[str] = mapped_column(
        String(32),
        unique=True,
        nullable=False,
    )

    vehicle_type: Mapped[str] = mapped_column(
        String(40),
        nullable=False,
    )

    payload_capacity_kg: Mapped[float] = mapped_column(
        nullable=False,
    )

    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="active",
    )

    created_at: Mapped[datetime] = mapped_column(
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
    )

    updated_at: Mapped[datetime] = mapped_column(
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )