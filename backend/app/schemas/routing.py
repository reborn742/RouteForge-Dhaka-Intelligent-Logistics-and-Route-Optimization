
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Coordinate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    latitude: float = Field(
        ge=-90,
        le=90,
        allow_inf_nan=False,
    )
    longitude: float = Field(
        ge=-180,
        le=180,
        allow_inf_nan=False,
    )


class RoutingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    origin: Coordinate
    destination: Coordinate
    algorithm: Literal["dijkstra", "astar", "both"] = "both"


class SnappedLocation(BaseModel):
    requested: Coordinate
    node_id: str
    snapped_coordinate: Coordinate
    snapping_distance_m: float = Field(ge=0, allow_inf_nan=False)


class RouteGeometry(BaseModel):
    type: Literal["LineString"] = "LineString"

    # GeoJSON coordinate order is longitude, latitude.
    coordinates: list[tuple[float, float]] = Field(min_length=1)


class AlgorithmResult(BaseModel):
    algorithm: Literal["Dijkstra", "A*"]
    distance_m: float = Field(ge=0, allow_inf_nan=False)
    distance_km: float = Field(ge=0, allow_inf_nan=False)
    execution_time_ms: float = Field(ge=0, allow_inf_nan=False)
    explored_nodes: int = Field(ge=1)
    path_node_count: int = Field(ge=1)
    geometry: RouteGeometry


class RoadNetworkSummary(BaseModel):
    source: str = "OpenStreetMap"
    attribution: str = "© OpenStreetMap contributors"
    attribution_url: str = "https://www.openstreetmap.org/copyright"
    nodes: int = Field(ge=1)
    directed_edges: int = Field(ge=1)
    crs: str


class RoutingResponse(BaseModel):
    network: RoadNetworkSummary
    origin: SnappedLocation
    destination: SnappedLocation
    algorithm_results: list[AlgorithmResult] = Field(min_length=1)
