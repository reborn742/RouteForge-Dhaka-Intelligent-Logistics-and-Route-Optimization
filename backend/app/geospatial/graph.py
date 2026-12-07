
from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path
from typing import Any

import networkx as nx
import osmnx as ox
from pyproj import CRS, Transformer
from shapely.geometry import Point, shape
from shapely.geometry.base import BaseGeometry
from shapely.strtree import STRtree


PROJECT_ROOT = Path(__file__).resolve().parents[3]

GRAPH_PATH = (
    PROJECT_ROOT / "data" / "raw" / "osm" / "dhaka_drive.graphml"
)

BOUNDARY_PATH = (
    PROJECT_ROOT
    / "data"
    / "processed"
    / "boundaries"
    / "dhaka_city_corporations.geojson"
)

ASTAR_HEURISTIC_SCALE_KEY = "_routeforge_astar_heuristic_scale"


def haversine_distance(
    latitude_a: float,
    longitude_a: float,
    latitude_b: float,
    longitude_b: float,
) -> float:
    """Return great-circle distance between coordinates in meters."""
    earth_radius = 6_371_000.0

    lat_a = math.radians(latitude_a)
    lat_b = math.radians(latitude_b)
    delta_lat = lat_b - lat_a
    delta_lon = math.radians(longitude_b - longitude_a)

    value = (
        math.sin(delta_lat / 2) ** 2
        + math.cos(lat_a)
        * math.cos(lat_b)
        * math.sin(delta_lon / 2) ** 2
    )

    return 2 * earth_radius * math.asin(
        min(1.0, math.sqrt(value))
    )


def _validate_coordinate(
    latitude: float,
    longitude: float,
) -> None:
    """Validate a WGS84 latitude/longitude pair."""
    if not math.isfinite(latitude) or not math.isfinite(longitude):
        raise ValueError("Coordinates must be finite numbers.")

    if not -90 <= latitude <= 90:
        raise ValueError("Latitude must be between -90 and 90.")

    if not -180 <= longitude <= 180:
        raise ValueError("Longitude must be between -180 and 180.")


def _calculate_astar_heuristic_scale(
    graph: nx.MultiDiGraph,
    node_coordinates: dict[Any, tuple[float, float]],
) -> float:
    """
    Calculate a globally safe multiplier for the Haversine A* heuristic.

    For every directed edge, the scaled straight-line distance must not
    exceed that edge's stored traversal cost.

    A small numerical safety margin is applied to the minimum ratio.
    """
    minimum_ratio = 1.0

    for source, target, key, attributes in graph.edges(
        keys=True,
        data=True,
    ):
        try:
            length = float(attributes["length"])
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise ValueError(
                f"Road graph edge {source!r}->{target!r} "
                f"(key={key!r}) has no valid length."
            ) from exc

        if not math.isfinite(length) or length <= 0:
            raise ValueError(
                f"Road graph edge {source!r}->{target!r} "
                f"(key={key!r}) must have a finite positive length."
            )

        source_lat, source_lon = node_coordinates[source]
        target_lat, target_lon = node_coordinates[target]

        straight_distance = haversine_distance(
            source_lat,
            source_lon,
            target_lat,
            target_lon,
        )

        if straight_distance > 0:
            ratio = length / straight_distance
            minimum_ratio = min(minimum_ratio, ratio)

    if not math.isfinite(minimum_ratio) or minimum_ratio <= 0:
        raise ValueError(
            "Could not calculate a valid A* heuristic scale."
        )

    # Keep the heuristic strictly below the calculated theoretical limit
    # to provide a margin against floating-point rounding.
    scale = min(1.0, minimum_ratio) * (1.0 - 1e-12)

    if not math.isfinite(scale) or scale <= 0:
        raise ValueError("The calculated A* heuristic scale is invalid.")

    return scale


def get_astar_heuristic_scale(graph: nx.MultiDiGraph) -> float:
    """
    Return the cached admissible A* heuristic multiplier.

    If the graph has not been validated yet, calculate the multiplier
    defensively and cache it on the graph.

    The graph must remain immutable after this calculation.
    """
    cached_scale = graph.graph.get(ASTAR_HEURISTIC_SCALE_KEY)

    if cached_scale is not None:
        try:
            scale = float(cached_scale)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError(
                "The cached A* heuristic scale is invalid."
            ) from exc

        if not math.isfinite(scale) or not 0 < scale <= 1:
            raise ValueError(
                "The cached A* heuristic scale is invalid."
            )

        return scale

    if not isinstance(graph, nx.MultiDiGraph) or not graph.is_directed():
        raise ValueError(
            "A* requires a directed NetworkX MultiDiGraph."
        )

    node_coordinates: dict[Any, tuple[float, float]] = {}

    for node_id, attributes in graph.nodes(data=True):
        try:
            latitude = float(attributes["y"])
            longitude = float(attributes["x"])
            _validate_coordinate(latitude, longitude)
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise ValueError(
                f"Road graph node {node_id!r} has invalid coordinates."
            ) from exc

        node_coordinates[node_id] = (latitude, longitude)

    scale = _calculate_astar_heuristic_scale(
        graph,
        node_coordinates,
    )

    graph.graph[ASTAR_HEURISTIC_SCALE_KEY] = scale
    return scale


def validate_road_graph(graph: nx.MultiDiGraph) -> None:
    """
    Validate graph structure, coordinates, and routing edge lengths.

    A* heuristic admissibility is handled using a graph-wide scale rather
    than rejecting edges for tiny coordinate/length rounding differences.

    The graph is expected to be immutable after validation and loading.
    """
    if not isinstance(graph, nx.MultiDiGraph):
        raise ValueError("The road graph must be a NetworkX MultiDiGraph.")

    if not graph.is_directed():
        raise ValueError("The road graph must be directed.")

    if graph.number_of_nodes() == 0:
        raise ValueError("The road graph contains no nodes.")

    if graph.number_of_edges() == 0:
        raise ValueError("The road graph contains no edges.")

    node_coordinates: dict[Any, tuple[float, float]] = {}

    for node_id, attributes in graph.nodes(data=True):
        try:
            latitude = float(attributes["y"])
            longitude = float(attributes["x"])
            _validate_coordinate(latitude, longitude)
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise ValueError(
                f"Road graph node {node_id!r} has invalid coordinates."
            ) from exc

        node_coordinates[node_id] = (latitude, longitude)

    for source, target, key, attributes in graph.edges(
        keys=True,
        data=True,
    ):
        if source not in node_coordinates or target not in node_coordinates:
            raise ValueError(
                f"Road graph edge {source!r}->{target!r} "
                f"(key={key!r}) has an invalid endpoint."
            )

        try:
            length = float(attributes["length"])
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise ValueError(
                f"Road graph edge {source!r}->{target!r} "
                f"(key={key!r}) has no valid length."
            ) from exc

        if not math.isfinite(length) or length <= 0:
            raise ValueError(
                f"Road graph edge {source!r}->{target!r} "
                f"(key={key!r}) must have a finite positive length."
            )

    heuristic_scale = _calculate_astar_heuristic_scale(
        graph,
        node_coordinates,
    )

    graph.graph[ASTAR_HEURISTIC_SCALE_KEY] = heuristic_scale


@lru_cache(maxsize=1)
def load_road_graph() -> nx.MultiDiGraph:
    """Load, validate, and cache the local Dhaka road graph."""
    if not GRAPH_PATH.is_file():
        raise FileNotFoundError(
            f"Dhaka road graph does not exist: {GRAPH_PATH}"
        )

    try:
        graph = ox.load_graphml(filepath=GRAPH_PATH)
    except (OSError, ValueError, KeyError, nx.NetworkXError) as exc:
        raise ValueError(
            f"Could not read the Dhaka road graph: {exc}"
        ) from exc

    validate_road_graph(graph)
    return graph


@lru_cache(maxsize=1)
def load_operating_boundary() -> BaseGeometry:
    """Load and cache the combined DNCC and DSCC operating boundary."""
    if not BOUNDARY_PATH.is_file():
        raise FileNotFoundError(
            f"Dhaka operating boundary does not exist: {BOUNDARY_PATH}"
        )

    try:
        with BOUNDARY_PATH.open("r", encoding="utf-8") as file:
            data = json.load(file)

        features = data.get("features", [])

        if len(features) != 1:
            raise ValueError(
                "Expected exactly one combined Dhaka boundary feature."
            )

        geometry_data = features[0].get("geometry")

        if not geometry_data:
            raise ValueError(
                "Dhaka boundary feature does not contain geometry."
            )

        boundary = shape(geometry_data)

    except (OSError, json.JSONDecodeError, TypeError, KeyError) as exc:
        raise ValueError(
            f"Could not read Dhaka operating boundary: {exc}"
        ) from exc

    if boundary.is_empty:
        raise ValueError("Dhaka operating boundary is empty.")

    if not boundary.is_valid:
        raise ValueError("Dhaka operating boundary is invalid.")

    if boundary.geom_type not in {"Polygon", "MultiPolygon"}:
        raise ValueError(
            "Dhaka operating boundary must be a Polygon or MultiPolygon."
        )

    return boundary


def is_within_operating_area(
    latitude: float,
    longitude: float,
    boundary: BaseGeometry | None = None,
) -> bool:
    """Return whether a WGS84 coordinate lies inside the Dhaka boundary."""
    try:
        _validate_coordinate(latitude, longitude)
    except ValueError:
        return False

    operating_boundary = (
        boundary if boundary is not None else load_operating_boundary()
    )

    return operating_boundary.covers(Point(longitude, latitude))


@lru_cache(maxsize=2)
def _build_node_spatial_index(
    graph: nx.MultiDiGraph,
) -> tuple[STRtree, tuple[Any, ...], Transformer]:
    """
    Build a cached STRtree for graph nodes.

    The graph must not be modified after its index has been built.
    """
    if graph.number_of_nodes() == 0:
        raise ValueError("Cannot index an empty road graph.")

    node_ids: list[Any] = []
    coordinates: list[tuple[float, float]] = []

    for node_id, attributes in graph.nodes(data=True):
        try:
            latitude = float(attributes["y"])
            longitude = float(attributes["x"])
            _validate_coordinate(latitude, longitude)
        except (KeyError, TypeError, ValueError, OverflowError) as exc:
            raise ValueError(
                f"Road graph node {node_id!r} has invalid coordinates."
            ) from exc

        node_ids.append(node_id)
        coordinates.append((longitude, latitude))

    mean_longitude = math.fsum(
        longitude for longitude, _ in coordinates
    ) / len(coordinates)

    mean_latitude = math.fsum(
        latitude for _, latitude in coordinates
    ) / len(coordinates)

    if not -80 <= mean_latitude <= 84:
        raise ValueError(
            "The road graph is outside the supported UTM latitude range."
        )

    utm_zone = min(
        60,
        max(1, math.floor((mean_longitude + 180) / 6) + 1),
    )

    epsg_code = (
        32600 + utm_zone
        if mean_latitude >= 0
        else 32700 + utm_zone
    )

    transformer = Transformer.from_crs(
        CRS.from_epsg(4326),
        CRS.from_epsg(epsg_code),
        always_xy=True,
    )

    projected_points = []

    for longitude, latitude in coordinates:
        x, y = transformer.transform(longitude, latitude)

        if not math.isfinite(x) or not math.isfinite(y):
            raise ValueError(
                "Could not project all road graph node coordinates."
            )

        projected_points.append(Point(x, y))

    return STRtree(projected_points), tuple(node_ids), transformer


def find_nearest_node(
    graph: nx.MultiDiGraph,
    latitude: float,
    longitude: float,
) -> tuple[Any, float]:
    """
    Find the nearest graph node using the cached projected spatial index.

    Returns the node ID and its Haversine distance from the requested point.
    """
    _validate_coordinate(latitude, longitude)

    if graph.number_of_nodes() == 0:
        raise ValueError("Cannot find a node in an empty road graph.")

    tree, node_ids, transformer = _build_node_spatial_index(graph)

    projected_x, projected_y = transformer.transform(
        longitude,
        latitude,
    )

    if not math.isfinite(projected_x) or not math.isfinite(projected_y):
        raise ValueError("Could not project the requested coordinate.")

    query_point = Point(projected_x, projected_y)

    nearest_indices = tree.query_nearest(
        query_point,
        all_matches=True,
    )

    if len(nearest_indices) == 0:
        raise ValueError("Could not find a nearby road graph node.")

    nearest_node = None
    minimum_distance = math.inf

    for index in nearest_indices:
        node_id = node_ids[int(index)]
        node_attributes = graph.nodes[node_id]

        distance = haversine_distance(
            latitude,
            longitude,
            float(node_attributes["y"]),
            float(node_attributes["x"]),
        )

        if distance < minimum_distance:
            minimum_distance = distance
            nearest_node = node_id

    if nearest_node is None:
        raise ValueError("Could not find a nearby road graph node.")

    return nearest_node, minimum_distance
