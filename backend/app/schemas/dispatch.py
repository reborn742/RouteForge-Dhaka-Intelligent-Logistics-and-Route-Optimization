
from datetime import datetime, timezone
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
)


DispatchStatus = Literal[
    "draft",
    "optimized",
    "ready",
    "in_progress",
    "completed",
    "cancelled",
]

AssignmentStatus = Literal[
    "assigned",
    "in_progress",
    "completed",
    "cancelled",
]

StopType = Literal["pickup", "delivery"]

StopStatus = Literal[
    "pending",
    "arrived",
    "completed",
    "skipped",
    "cancelled",
]


class DispatchRunCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    vehicle_id: int = Field(gt=0)

    start_latitude: float = Field(
        ge=-90,
        le=90,
        allow_inf_nan=False,
    )
    start_longitude: float = Field(
        ge=-180,
        le=180,
        allow_inf_nan=False,
    )

    end_latitude: float | None = Field(
        default=None,
        ge=-90,
        le=90,
        allow_inf_nan=False,
    )
    end_longitude: float | None = Field(
        default=None,
        ge=-180,
        le=180,
        allow_inf_nan=False,
    )

    planned_start_at: datetime | None = None

    @field_validator("planned_start_at")
    @classmethod
    def normalize_planned_start(
        cls,
        value: datetime | None,
    ) -> datetime | None:
        if value is None:
            return None

        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError(
                "Planned start datetime must include a timezone."
            )

        return value.astimezone(timezone.utc)

    @field_validator("end_longitude")
    @classmethod
    def validate_end_coordinates(
        cls,
        value: float | None,
        info,
    ) -> float | None:
        start = info.data.get("end_latitude")

        if (start is None) != (value is None):
            raise ValueError(
                "Both ending latitude and longitude must be provided together."
            )

        return value


class AssignmentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    delivery_id: int = Field(gt=0)


class DispatchRunRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    vehicle_id: int
    status: DispatchStatus

    start_latitude: float
    start_longitude: float

    end_latitude: float | None
    end_longitude: float | None

    planned_start_at: datetime | None

    total_distance_m: float | None
    estimated_duration_s: int | None

    optimization_algorithm: str | None
    optimized_at: datetime | None

    created_at: datetime
    updated_at: datetime


class DeliveryAssignmentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    dispatch_run_id: int
    delivery_id: int
    status: AssignmentStatus
    assigned_at: datetime
    updated_at: datetime


class RouteStopRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    dispatch_run_id: int
    assignment_id: int
    stop_type: StopType
    sequence: int | None
    address: str
    latitude: float
    longitude: float
    status: StopStatus
    arrived_at: datetime | None
    completed_at: datetime | None
    created_at: datetime


class DispatchRunDetail(DispatchRunRead):
    assignments: list[DeliveryAssignmentRead]
    stops: list[RouteStopRead]
