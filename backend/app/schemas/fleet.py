from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


VehicleStatus = Literal["active", "inactive", "maintenance", "retired"]


class VehicleCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    registration_number: str = Field(min_length=1, max_length=32)
    vehicle_type: str = Field(min_length=1, max_length=40)
    payload_capacity_kg: float = Field(gt=0, allow_inf_nan=False)
    status: VehicleStatus = "active"

    @field_validator("registration_number")
    @classmethod
    def normalize_registration(cls, value: str) -> str:
        value = value.strip().upper()
        if not value:
            raise ValueError("Registration number cannot be blank.")
        return value

    @field_validator("vehicle_type")
    @classmethod
    def normalize_vehicle_type(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Vehicle type cannot be blank.")
        return value


class VehicleUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    registration_number: str | None = Field(
        default=None,
        min_length=1,
        max_length=32,
    )
    vehicle_type: str | None = Field(
        default=None,
        min_length=1,
        max_length=40,
    )
    payload_capacity_kg: float | None = Field(
        default=None,
        gt=0,
        allow_inf_nan=False,
    )
    status: VehicleStatus | None = None

    @field_validator("registration_number")
    @classmethod
    def normalize_registration(cls, value: str | None) -> str | None:
        if value is None:
            return value
        value = value.strip().upper()
        if not value:
            raise ValueError("Registration number cannot be blank.")
        return value

    @field_validator("vehicle_type")
    @classmethod
    def normalize_vehicle_type(cls, value: str | None) -> str | None:
        if value is None:
            return value
        value = value.strip()
        if not value:
            raise ValueError("Vehicle type cannot be blank.")
        return value


class VehicleRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    registration_number: str
    vehicle_type: str
    payload_capacity_kg: float
    status: VehicleStatus