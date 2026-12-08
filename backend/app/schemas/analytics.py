
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field


class AnalyticsOverview(BaseModel):
    model_config = ConfigDict(extra="forbid")

    generated_at: datetime
    dispatch_runs_by_status: dict[str, int]
    deliveries_by_status: dict[str, int]
    vehicles_by_status: dict[str, int]
    active_vehicles: int = Field(ge=0)
    vehicles_on_active_dispatch: int = Field(ge=0)
    fleet_utilization_percent: float | None = Field(
        default=None,
        ge=0,
        le=100,
    )


class RouteAnalytics(BaseModel):
    model_config = ConfigDict(extra="forbid")

    generated_at: datetime
    completed_dispatch_runs: int = Field(ge=0)
    completed_runs_with_planned_distance: int = Field(ge=0)
    completed_runs_missing_planned_distance: int = Field(ge=0)
    completed_planned_distance_total_m: float = Field(ge=0)
    completed_planned_distance_average_m: float | None = Field(
        default=None,
        ge=0,
    )
    completed_runs_by_algorithm: dict[str, int]


class StopAnalytics(BaseModel):
    model_config = ConfigDict(extra="forbid")

    generated_at: datetime
    stops_by_status: dict[str, int]
    total_stops: int = Field(ge=0)
    completed_stops: int = Field(ge=0)
    completed_stops_with_valid_service_time: int = Field(ge=0)
    completed_stops_without_valid_service_time: int = Field(ge=0)
    average_service_time_s: float | None = Field(default=None, ge=0)
    total_service_time_s: float = Field(ge=0)


class AnalyticsTrendDay(BaseModel):
    model_config = ConfigDict(extra="forbid")

    date: date
    dispatches_created: int = Field(ge=0)
    deliveries_created: int = Field(ge=0)
    stops_completed: int = Field(ge=0)


class AnalyticsTrends(BaseModel):
    model_config = ConfigDict(extra="forbid")

    generated_at: datetime
    start_date: date
    end_date: date
    days: list[AnalyticsTrendDay]
