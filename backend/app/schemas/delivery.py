from datetime import datetime, timezone
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)


DeliveryStatus = Literal[
    "pending",
    "in_transit",
    "delivered",
    "cancelled",
]


class DeliveryCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reference_code: str = Field(min_length=1, max_length=40)

    pickup_address: str = Field(min_length=1, max_length=500)
    pickup_latitude: float = Field(ge=-90, le=90, allow_inf_nan=False)
    pickup_longitude: float = Field(ge=-180, le=180, allow_inf_nan=False)

    delivery_address: str = Field(min_length=1, max_length=500)
    delivery_latitude: float = Field(ge=-90, le=90, allow_inf_nan=False)
    delivery_longitude: float = Field(ge=-180, le=180, allow_inf_nan=False)

    weight_kg: float = Field(gt=0, allow_inf_nan=False)
    priority: int = Field(default=3, ge=1, le=5)

    delivery_window_start: datetime | None = None
    delivery_window_end: datetime | None = None

    @field_validator("reference_code")
    @classmethod
    def normalize_reference(cls, value: str) -> str:
        value = value.strip().upper()
        if not value:
            raise ValueError("Reference code cannot be blank.")
        return value

    @field_validator(
        "pickup_address",
        "delivery_address",
    )
    @classmethod
    def normalize_address(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Address cannot be blank.")
        return value

    @field_validator(
        "delivery_window_start",
        "delivery_window_end",
    )
    @classmethod
    def normalize_window_datetime(
        cls,
        value: datetime | None,
    ) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Delivery window datetimes must include a timezone.")
        return value.astimezone(timezone.utc)

    @model_validator(mode="after")
    def validate_delivery_window(self):
        start = self.delivery_window_start
        end = self.delivery_window_end

        if start is not None and end is not None and end < start:
            raise ValueError(
                "Delivery window end must be at or after its start."
            )

        return self


class DeliveryUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pickup_address: str | None = Field(default=None, min_length=1, max_length=500)
    pickup_latitude: float | None = Field(
        default=None, ge=-90, le=90, allow_inf_nan=False
    )
    pickup_longitude: float | None = Field(
        default=None, ge=-180, le=180, allow_inf_nan=False
    )

    delivery_address: str | None = Field(
        default=None, min_length=1, max_length=500
    )
    delivery_latitude: float | None = Field(
        default=None, ge=-90, le=90, allow_inf_nan=False
    )
    delivery_longitude: float | None = Field(
        default=None, ge=-180, le=180, allow_inf_nan=False
    )

    weight_kg: float | None = Field(
        default=None, gt=0, allow_inf_nan=False
    )
    priority: int | None = Field(default=None, ge=1, le=5)

    delivery_window_start: datetime | None = None
    delivery_window_end: datetime | None = None

    @field_validator(
        "pickup_address",
        "delivery_address",
    )
    @classmethod
    def normalize_address(cls, value: str | None) -> str | None:
        if value is None:
            return value
        value = value.strip()
        if not value:
            raise ValueError("Address cannot be blank.")
        return value

    @field_validator(
        "delivery_window_start",
        "delivery_window_end",
    )
    @classmethod
    def normalize_window_datetime(
        cls,
        value: datetime | None,
    ) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Delivery window datetimes must include a timezone.")
        return value.astimezone(timezone.utc)


class DeliveryStatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: DeliveryStatus


class DeliveryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    reference_code: str

    pickup_address: str
    pickup_latitude: float
    pickup_longitude: float

    delivery_address: str
    delivery_latitude: float
    delivery_longitude: float

    weight_kg: float
    priority: int
    status: DeliveryStatus

    delivery_window_start: datetime | None
    delivery_window_end: datetime | None
