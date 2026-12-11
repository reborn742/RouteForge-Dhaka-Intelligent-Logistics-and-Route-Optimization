from __future__ import annotations

from typing import Any

import networkx as nx
from fastapi import APIRouter, Depends, HTTPException, status

from app.api.v1.dependencies import require_roles
from app.algorithms.shortest_path.engine import astar, dijkstra
from app.geospatial.graph import (
    find_nearest_node,
    is_within_operating_area,
    load_operating_boundary,
    load_road_graph,
)
from app.schemas.routing import (
    AlgorithmResult,
    Coordinate,
    RoadNetworkSummary,
    RouteGeometry,
    RoutingRequest,
    RoutingResponse,
    SnappedLocation,
)


router = APIRouter(
    prefix="/routing",
    tags=["Routing"],
    dependencies=[
        Depends(require_roles("admin", "dispatcher")),
    ],
)

MAX_SNAPPING_DISTANCE_M = 1_000.0


def build_snapped_location(
    graph: nx.MultiDiGraph,
    requested: Coordinate,
    node_id: Any,
    snapping_distance: float,
) -> SnappedLocation:
    """Build the response representation of a snapped location."""
    try:
        node_attributes = graph.nodes[node_id]

        return SnappedLocation(
            requested=requested,
            node_id=str(node_id),
            snapped_coordinate=Coordinate(
                latitude=float(node_attributes["y"]),
                longitude=float(node_attributes["x"]),
            ),
            snapping_distance_m=snapping_distance,
        )
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        raise ValueError(
            f"Could not construct snapped location for node {node_id!r}."
        ) from exc


def build_algorithm_result(
    graph: nx.MultiDiGraph,
    result: dict[str, Any],
) -> AlgorithmResult:
    """Convert an algorithm result into the public API response model."""
    coordinates = []

    for node_id in result["path"]:
        try:
            attributes = graph.nodes[node_id]
            longitude = float(attributes["x"])
            latitude = float(attributes["y"])
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise ValueError(
                f"Route contains a node with invalid coordinates: {node_id!r}."
            ) from exc

        # GeoJSON coordinates are [longitude, latitude].
        coordinates.append((longitude, latitude))

    distance_m = float(result["distance_m"])

    return AlgorithmResult(
        algorithm=result["algorithm"],
        distance_m=distance_m,
        distance_km=distance_m / 1000,
        execution_time_ms=float(result["execution_time_ms"]),
        explored_nodes=int(result["explored_nodes"]),
        path_node_count=len(result["path"]),
        geometry=RouteGeometry(coordinates=coordinates),
    )


def _load_routing_data() -> tuple[nx.MultiDiGraph, Any]:
    """Load routing dependencies and translate data errors into HTTP 503."""
    try:
        return load_road_graph(), load_operating_boundary()
    except (FileNotFoundError, OSError, ValueError, KeyError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "The routing network or operating boundary "
                "is unavailable or invalid."
            ),
        ) from exc


@router.post(
    "/shortest-path",
    response_model=RoutingResponse,
    summary="Calculate a shortest road route",
    description=(
        "Calculate a route within the Dhaka North and South City "
        "Corporation operating area using Dijkstra, A*, or both algorithms."
    ),
)
def calculate_shortest_path(
    request: RoutingRequest,
) -> RoutingResponse:
    graph, boundary = _load_routing_data()

    if not is_within_operating_area(
        request.origin.latitude,
        request.origin.longitude,
        boundary,
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Origin is outside the Dhaka operating area (DNCC and DSCC).",
        )

    if not is_within_operating_area(
        request.destination.latitude,
        request.destination.longitude,
        boundary,
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                "Destination is outside the Dhaka operating area "
                "(DNCC and DSCC)."
            ),
        )

    try:
        start_node, start_snap_distance = find_nearest_node(
            graph,
            request.origin.latitude,
            request.origin.longitude,
        )

        end_node, end_snap_distance = find_nearest_node(
            graph,
            request.destination.latitude,
            request.destination.longitude,
        )
    except (ValueError, KeyError, TypeError, OverflowError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The road network could not snap the requested locations.",
        ) from exc

    if start_snap_distance > MAX_SNAPPING_DISTANCE_M:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                "Origin is too far from the downloaded road network. "
                f"Nearest road node is {start_snap_distance:.1f} m away."
            ),
        )

    if end_snap_distance > MAX_SNAPPING_DISTANCE_M:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                "Destination is too far from the downloaded road network. "
                f"Nearest road node is {end_snap_distance:.1f} m away."
            ),
        )

    algorithms = {
        "dijkstra": dijkstra,
        "astar": astar,
    }

    selected_algorithms = (
        ["dijkstra", "astar"]
        if request.algorithm == "both"
        else [request.algorithm]
    )

    results: list[AlgorithmResult] = []

    for algorithm_name in selected_algorithms:
        algorithm = algorithms[algorithm_name]

        try:
            result = algorithm(graph, start_node, end_node)
            results.append(build_algorithm_result(graph, result))

        except nx.NetworkXNoPath as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=(
                    f"No directed road route exists using "
                    f"{algorithm_name}."
                ),
            ) from exc

        except (ValueError, KeyError, TypeError, RuntimeError) as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=(
                    "The routing engine encountered invalid "
                    "road-network data."
                ),
            ) from exc

    return RoutingResponse(
        network=RoadNetworkSummary(
            nodes=graph.number_of_nodes(),
            directed_edges=graph.number_of_edges(),
            crs=str(graph.graph.get("crs", "unknown")),
        ),
        origin=build_snapped_location(
            graph,
            request.origin,
            start_node,
            start_snap_distance,
        ),
        destination=build_snapped_location(
            graph,
            request.destination,
            end_node,
            end_snap_distance,
        ),
        algorithm_results=results,
    )
