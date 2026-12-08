from datetime import datetime, timezone

from sqlalchemy import CheckConstraint, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Delivery(Base):
    __tablename__ = "deliveries"

    __table_args__ = (
        CheckConstraint(
            "weight_kg > 0",
            name="ck_deliveries_positive_weight",
        ),
        CheckConstraint(
            "priority BETWEEN 1 AND 5",
            name="ck_deliveries_valid_priority",
        ),
        CheckConstraint(
            "pickup_latitude BETWEEN -90 AND 90",
            name="ck_deliveries_pickup_latitude",
        ),
        CheckConstraint(
            "pickup_longitude BETWEEN -180 AND 180",
            name="ck_deliveries_pickup_longitude",
        ),
        CheckConstraint(
            "delivery_latitude BETWEEN -90 AND 90",
            name="ck_deliveries_delivery_latitude",
        ),
        CheckConstraint(
            "delivery_longitude BETWEEN -180 AND 180",
            name="ck_deliveries_delivery_longitude",
        ),
        CheckConstraint(
            "status IN ('pending', 'in_transit', 'delivered', 'cancelled')",
            name="ck_deliveries_valid_status",
        ),
        CheckConstraint(
            "delivery_window_end IS NULL "
            "OR delivery_window_start IS NULL "
            "OR delivery_window_end >= delivery_window_start",
            name="ck_deliveries_valid_delivery_window",
        ),
        Index("ix_deliveries_status_priority", "status", "priority"),
        Index("ix_deliveries_created_at", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    reference_code: Mapped[str] = mapped_column(
        String(40),
        unique=True,
        nullable=False,
    )

    pickup_address: Mapped[str] = mapped_column(
        String(500),
        nullable=False,
    )

    pickup_latitude: Mapped[float] = mapped_column(nullable=False)
    pickup_longitude: Mapped[float] = mapped_column(nullable=False)

    delivery_address: Mapped[str] = mapped_column(
        String(500),
        nullable=False,
    )

    delivery_latitude: Mapped[float] = mapped_column(nullable=False)
    delivery_longitude: Mapped[float] = mapped_column(nullable=False)

    weight_kg: Mapped[float] = mapped_column(nullable=False)

    priority: Mapped[int] = mapped_column(
        nullable=False,
        default=3,
    )

    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="pending",
    )

    delivery_window_start: Mapped[datetime | None] = mapped_column(
        nullable=True,
    )

    delivery_window_end: Mapped[datetime | None] = mapped_column(
        nullable=True,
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
