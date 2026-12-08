
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal, Sequence

import networkx as nx
from shapely.geometry.base import BaseGeometry

from app.geospatial.graph import (
    find_nearest_node,
    is_within_operating_area,
    load_operating_boundary,
)


StopType = Literal["pickup", "delivery"]
ALGORITHM_NAME = "nearest_feasible_neighbor"


@dataclass(frozen=True, slots=True)
class DeliveryInput:
    delivery_id: int
    pickup_address: str
    pickup_latitude: float
    pickup_longitude: float
    delivery_address: str
    delivery_latitude: float
    delivery_longitude: float
    weight_kg: float
    priority: int = 3


@dataclass(frozen=True, slots=True)
class OptimizedStop:
    delivery_id: int
    stop_type: StopType
    sequence: int
    address: str
    latitude: float
    longitude: float
    node_id: int | str
    snap_distance_m: float
    leg_distance_m: float
    cumulative_distance_m: float


@dataclass(frozen=True, slots=True)
class RouteOptimizationResult:
    algorithm: str
    stops: tuple[OptimizedStop, ...]
    total_distance_m: float
    starting_snap_distance_m: float
    ending_snap_distance_m: float | None


@dataclass(frozen=True, slots=True)
class _RoutePoint:
    latitude: float
    longitude: float
    node_id: int | str
    snap_distance_m: float


@dataclass(frozen=True, slots=True)
class _CandidateStop:
    delivery_id: int
    stop_type: StopType
    address: str
    latitude: float
    longitude: float
    weight_kg: float
    priority: int
    point_index: int
    node_id: int | str
    snap_distance_m: float


def _validate_finite_number(value: float, field_name: str) -> None:
    if not math.isfinite(value):
        raise ValueError(f"{field_name} must be a finite number.")


def _validate_coordinate(
    latitude: float,
    longitude: float,
    field_name: str,
) -> None:
    _validate_finite_number(latitude, f"{field_name} latitude")
    _validate_finite_number(longitude, f"{field_name} longitude")

    if not -90 <= latitude <= 90:
        raise ValueError(f"{field_name} latitude is outside valid bounds.")

    if not -180 <= longitude <= 180:
        raise ValueError(f"{field_name} longitude is outside valid bounds.")


def _snap_point(
    graph: nx.MultiDiGraph,
    boundary: BaseGeometry,
    latitude: float,
    longitude: float,
    field_name: str,
    max_snapping_distance_m: float,
) -> _RoutePoint:
    _validate_coordinate(latitude, longitude, field_name)

    if not is_within_operating_area(latitude, longitude, boundary):
        raise ValueError(
            f"{field_name} is outside the Dhaka operating area."
        )

    try:
        node_id, snap_distance_m = find_nearest_node(
            graph, latitude, longitude
        )
    except (ValueError, KeyError) as exc:
        raise ValueError(
            f"Could not snap {field_name} to the road network."
        ) from exc

    if not math.isfinite(snap_distance_m) or snap_distance_m < 0:
        raise ValueError(
            f"{field_name} produced an invalid snapping distance."
        )

    if snap_distance_m > max_snapping_distance_m:
        raise ValueError(
            f"{field_name} is too far from a routable road "
            f"({snap_distance_m:.1f} m; maximum "
            f"{max_snapping_distance_m:.1f} m)."
        )

    return _RoutePoint(
        latitude=latitude,
        longitude=longitude,
        node_id=node_id,
        snap_distance_m=snap_distance_m,
    )


def _build_distance_lookup(
    graph: nx.MultiDiGraph,
    points: Sequence[_RoutePoint],
) -> dict[tuple[int, int], float]:
    """
    Calculate directed shortest distances between route points.

    Process one source node at a time. This avoids retaining a complete
    graph-distance dictionary for every source simultaneously.
    """
    source_indices: dict[object, list[int]] = {}

    for index, point in enumerate(points):
        source_indices.setdefault(point.node_id, []).append(index)

    lookup: dict[tuple[int, int], float] = {}

    for source_node, indices in source_indices.items():
        distances = nx.single_source_dijkstra_path_length(
            graph,
            source=source_node,
            weight="length",
        )

        for source_index in indices:
            for target_index, target_point in enumerate(points):
                distance = distances.get(target_point.node_id)

                if distance is not None:
                    lookup[(source_index, target_index)] = float(distance)

        del distances

    return lookup


def _is_feasible_sequence(
    sequence: Sequence[_CandidateStop],
    capacity_kg: float,
) -> bool:
    picked: set[int] = set()
    delivered: set[int] = set()
    onboard_weight = 0.0

    for stop in sequence:
        if stop.stop_type == "pickup":
            if stop.delivery_id in picked:
                return False

            picked.add(stop.delivery_id)
            onboard_weight += stop.weight_kg

            if onboard_weight > capacity_kg + 1e-9:
                return False

        else:
            if stop.delivery_id not in picked:
                return False

            if stop.delivery_id in delivered:
                return False

            delivered.add(stop.delivery_id)
            onboard_weight -= stop.weight_kg

            if onboard_weight < -1e-9:
                return False

    return (
        len(picked) == len(delivered)
        and abs(onboard_weight) <= 1e-9
    )


def optimize_delivery_route(
    graph: nx.MultiDiGraph,
    *,
    start_latitude: float,
    start_longitude: float,
    deliveries: Sequence[DeliveryInput],
    vehicle_capacity_kg: float,
    end_latitude: float | None = None,
    end_longitude: float | None = None,
    max_snapping_distance_m: float = 1_000.0,
    boundary: BaseGeometry | None = None,
) -> RouteOptimizationResult:
    """
    Build a feasible single-vehicle pickup-and-delivery route.

    Uses a deterministic nearest-feasible-neighbor heuristic.
    It does not guarantee a globally optimal route.

    Distances represent directed road-network distance between snapped
    graph nodes. Off-road snapping connectors are reported separately
    and are not included in total_distance_m.
    """
    if not isinstance(graph, nx.MultiDiGraph) or not graph.is_directed():
        raise ValueError(
            "Optimization requires a directed NetworkX MultiDiGraph."
        )

    _validate_coordinate(
        start_latitude, start_longitude, "Starting location"
    )
    _validate_finite_number(vehicle_capacity_kg, "Vehicle capacity")
    _validate_finite_number(
        max_snapping_distance_m, "Maximum snapping distance"
    )

    if vehicle_capacity_kg <= 0:
        raise ValueError("Vehicle capacity must be greater than zero.")

    if max_snapping_distance_m <= 0:
        raise ValueError(
            "Maximum snapping distance must be greater than zero."
        )

    if (end_latitude is None) != (end_longitude is None):
        raise ValueError(
            "Both ending latitude and longitude must be provided together."
        )

    if end_latitude is not None and end_longitude is not None:
        _validate_coordinate(
            end_latitude, end_longitude, "Ending location"
        )

    delivery_ids = [delivery.delivery_id for delivery in deliveries]

    if len(delivery_ids) != len(set(delivery_ids)):
        raise ValueError("Delivery IDs must be unique.")

    operating_boundary = (
        boundary if boundary is not None else load_operating_boundary()
    )

    start_point = _snap_point(
        graph,
        operating_boundary,
        start_latitude,
        start_longitude,
        "Starting location",
        max_snapping_distance_m,
    )

    end_point = None

    if end_latitude is not None and end_longitude is not None:
        end_point = _snap_point(
            graph,
            operating_boundary,
            end_latitude,
            end_longitude,
            "Ending location",
            max_snapping_distance_m,
        )

    points: list[_RoutePoint] = [start_point]
    candidates: list[_CandidateStop] = []

    for delivery in deliveries:
        if delivery.delivery_id <= 0:
            raise ValueError("Delivery IDs must be positive integers.")

        _validate_finite_number(
            delivery.weight_kg,
            f"Delivery {delivery.delivery_id} weight",
        )

        if delivery.weight_kg <= 0:
            raise ValueError(
                f"Delivery {delivery.delivery_id} weight must be positive."
            )

        if delivery.weight_kg > vehicle_capacity_kg:
            raise ValueError(
                f"Delivery {delivery.delivery_id} exceeds vehicle capacity."
            )

        if not 1 <= delivery.priority <= 5:
            raise ValueError(
                f"Delivery {delivery.delivery_id} priority must be 1–5."
            )

        if (
            not delivery.pickup_address.strip()
            or not delivery.delivery_address.strip()
        ):
            raise ValueError(
                f"Delivery {delivery.delivery_id} has an empty address."
            )

        pickup = _snap_point(
            graph,
            operating_boundary,
            delivery.pickup_latitude,
            delivery.pickup_longitude,
            f"Delivery {delivery.delivery_id} pickup",
            max_snapping_distance_m,
        )

        destination = _snap_point(
            graph,
            operating_boundary,
            delivery.delivery_latitude,
            delivery.delivery_longitude,
            f"Delivery {delivery.delivery_id} destination",
            max_snapping_distance_m,
        )

        points.extend([pickup, destination])
        pickup_index = len(points) - 2
        delivery_index = len(points) - 1

        candidates.extend([
            _CandidateStop(
                delivery_id=delivery.delivery_id,
                stop_type="pickup",
                address=delivery.pickup_address,
                latitude=delivery.pickup_latitude,
                longitude=delivery.pickup_longitude,
                weight_kg=delivery.weight_kg,
                priority=delivery.priority,
                point_index=pickup_index,
                node_id=pickup.node_id,
                snap_distance_m=pickup.snap_distance_m,
            ),
            _CandidateStop(
                delivery_id=delivery.delivery_id,
                stop_type="delivery",
                address=delivery.delivery_address,
                latitude=delivery.delivery_latitude,
                longitude=delivery.delivery_longitude,
                weight_kg=delivery.weight_kg,
                priority=delivery.priority,
                point_index=delivery_index,
                node_id=destination.node_id,
                snap_distance_m=destination.snap_distance_m,
            ),
        ])

    if end_point is not None:
        points.append(end_point)

    distance_lookup = _build_distance_lookup(graph, points)

    if not candidates:
        end_distance = None

        if end_point is not None:
            end_distance = distance_lookup.get((0, len(points) - 1))

            if end_distance is None:
                raise ValueError(
                    "The ending location is unreachable from the start."
                )

        return RouteOptimizationResult(
            algorithm=ALGORITHM_NAME,
            stops=(),
            total_distance_m=end_distance or 0.0,
            starting_snap_distance_m=start_point.snap_distance_m,
            ending_snap_distance_m=(
                end_point.snap_distance_m if end_point else None
            ),
        )

    remaining_pickups = {
        stop.delivery_id
        for stop in candidates
        if stop.stop_type == "pickup"
    }

    picked: set[int] = set()
    delivered: set[int] = set()
    ordered_stops: list[_CandidateStop] = []

    current_point_index = 0
    onboard_weight = 0.0

    while len(delivered) < len(deliveries):
        feasible: list[
            tuple[float, int, int, int, _CandidateStop]
        ] = []

        for stop in candidates:
            if stop.stop_type == "pickup":
                if stop.delivery_id not in remaining_pickups:
                    continue

                if (
                    onboard_weight + stop.weight_kg
                    > vehicle_capacity_kg + 1e-9
                ):
                    continue

            else:
                if stop.delivery_id not in picked:
                    continue

                if stop.delivery_id in delivered:
                    continue

            leg_distance = distance_lookup.get(
                (current_point_index, stop.point_index)
            )

            if leg_distance is None:
                continue

            feasible.append((
                leg_distance,
                -stop.priority,
                stop.delivery_id,
                0 if stop.stop_type == "pickup" else 1,
                stop,
            ))

        if not feasible:
            raise ValueError(
                "No feasible reachable next stop exists. Check road "
                "connectivity, operating-area coverage, and capacity."
            )

        leg_distance, _, _, _, selected = min(feasible)
        ordered_stops.append(selected)
        current_point_index = selected.point_index

        if selected.stop_type == "pickup":
            remaining_pickups.remove(selected.delivery_id)
            picked.add(selected.delivery_id)
            onboard_weight += selected.weight_kg
        else:
            delivered.add(selected.delivery_id)
            onboard_weight -= selected.weight_kg

        if onboard_weight < -1e-9:
            raise RuntimeError("Optimizer produced a negative onboard load.")

    if not _is_feasible_sequence(ordered_stops, vehicle_capacity_kg):
        raise RuntimeError(
            "Optimizer produced a route that violates pickup or capacity constraints."
        )

    total_distance_m = 0.0
    optimized_stops: list[OptimizedStop] = []
    previous_point_index = 0

    for sequence, stop in enumerate(ordered_stops, start=1):
        leg_distance = distance_lookup[
            (previous_point_index, stop.point_index)
        ]
        total_distance_m += leg_distance

        optimized_stops.append(OptimizedStop(
            delivery_id=stop.delivery_id,
            stop_type=stop.stop_type,
            sequence=sequence,
            address=stop.address,
            latitude=stop.latitude,
            longitude=stop.longitude,
            node_id=stop.node_id,
            snap_distance_m=stop.snap_distance_m,
            leg_distance_m=leg_distance,
            cumulative_distance_m=total_distance_m,
        ))

        previous_point_index = stop.point_index

    if end_point is not None:
        end_index = len(points) - 1
        final_leg = distance_lookup.get(
            (previous_point_index, end_index)
        )

        if final_leg is None:
            raise ValueError(
                "The ending location is unreachable from the final stop."
            )

        total_distance_m += final_leg

    return RouteOptimizationResult(
        algorithm=ALGORITHM_NAME,
        stops=tuple(optimized_stops),
        total_distance_m=total_distance_m,
        starting_snap_distance_m=start_point.snap_distance_m,
        ending_snap_distance_m=(
            end_point.snap_distance_m if end_point else None
        ),
    )
