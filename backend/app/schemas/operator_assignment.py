
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class OperatorAssignmentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: int = Field(gt=0)
    vehicle_id: int = Field(gt=0)


class OperatorAssignmentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    vehicle_id: int
    assigned_at: datetime
    revoked_at: datetime | None
