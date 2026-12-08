
from __future__ import annotations

import networkx as nx
import pytest
from shapely.geometry import box

from app.algorithms.route_optimization import engine
from app.algorithms.route_optimization.engine import (
    DeliveryInput,
    optimize_delivery_route,
)


@pytest.fixture
def road_graph() -> nx.MultiDiGraph:
    graph = nx.MultiDiGraph()

    for node in range(6):
        graph.add_node(node, x=float(node), y=0.0)

    # Directed road network.
    graph.add_edge(0, 1, length=100.0)
    graph.add_edge(1, 2, length=100.0)
    graph.add_edge(2, 3, length=100.0)
    graph.add_edge(3, 4, length=100.0)
    graph.add_edge(4, 5, length=100.0)

    # Additional directed connections.
    graph.add_edge(1, 3, length=250.0)
    graph.add_edge(2, 4, length=250.0)

    return graph


@pytest.fixture
def snapping_environment(monkeypatch):
    coordinate_to_node = {
        (23.700, 90.300): 0,
        (23.701, 90.301): 1,
        (23.702, 90.302): 2,
        (23.703, 90.303): 3,
        (23.704, 90.304): 4,
        (23.705, 90.305): 5,
    }

    def fake_find_nearest_node(graph, latitude, longitude):
        node_id = coordinate_to_node[(latitude, longitude)]
        return node_id, 0.0

    monkeypatch.setattr(
        engine,
        "find_nearest_node",
        fake_find_nearest_node,
    )

    monkeypatch.setattr(
        engine,
        "is_within_operating_area",
        lambda latitude, longitude, boundary: True,
    )

    return box(90.0, 23.0, 91.0, 24.0)


def make_delivery(
    delivery_id: int,
    pickup_node: int,
    delivery_node: int,
    weight_kg: float,
    priority: int = 3,
) -> DeliveryInput:
    coordinates = {
        0: (23.700, 90.300),
        1: (23.701, 90.301),
        2: (23.702, 90.302),
        3: (23.703, 90.303),
        4: (23.704, 90.304),
        5: (23.705, 90.305),
    }

    pickup_lat, pickup_lon = coordinates[pickup_node]
    delivery_lat, delivery_lon = coordinates[delivery_node]

    return DeliveryInput(
        delivery_id=delivery_id,
        pickup_address=f"Pickup {delivery_id}",
        pickup_latitude=pickup_lat,
        pickup_longitude=pickup_lon,
        delivery_address=f"Delivery {delivery_id}",
        delivery_latitude=delivery_lat,
        delivery_longitude=delivery_lon,
        weight_kg=weight_kg,
        priority=priority,
    )


def optimize(
    graph,
    boundary,
    deliveries,
    capacity=500.0,
    end_node=None,
):
    coordinates = {
        0: (23.700, 90.300),
        1: (23.701, 90.301),
        2: (23.702, 90.302),
        3: (23.703, 90.303),
        4: (23.704, 90.304),
        5: (23.705, 90.305),
    }

    kwargs = {}

    if end_node is not None:
        kwargs["end_latitude"], kwargs["end_longitude"] = (
            coordinates[end_node]
        )

    return optimize_delivery_route(
        graph,
        start_latitude=coordinates[0][0],
        start_longitude=coordinates[0][1],
        deliveries=deliveries,
        vehicle_capacity_kg=capacity,
        boundary=boundary,
        **kwargs,
    )


def test_route_respects_pickup_before_delivery(
    road_graph,
    snapping_environment,
):
    delivery = make_delivery(1, 1, 2, 100.0)

    result = optimize(
        road_graph,
        snapping_environment,
        [delivery],
    )

    assert len(result.stops) == 2
    assert result.stops[0].stop_type == "pickup"
    assert result.stops[1].stop_type == "delivery"
    assert result.stops[0].delivery_id == result.stops[1].delivery_id
    assert result.stops[0].sequence == 1
    assert result.stops[1].sequence == 2


def test_capacity_can_be_reused_after_delivery(
    road_graph,
    snapping_environment,
):
    deliveries = [
        make_delivery(1, 1, 2, 300.0),
        make_delivery(2, 3, 4, 300.0),
    ]

    result = optimize(
        road_graph,
        snapping_environment,
        deliveries,
        capacity=500.0,
    )

    assert len(result.stops) == 4

    first_delivery_index = next(
        index
        for index, stop in enumerate(result.stops)
        if stop.delivery_id == 1 and stop.stop_type == "delivery"
    )

    second_pickup_index = next(
        index
        for index, stop in enumerate(result.stops)
        if stop.delivery_id == 2 and stop.stop_type == "pickup"
    )

    assert first_delivery_index < second_pickup_index


def test_route_uses_directed_road_distances(
    road_graph,
    snapping_environment,
):
    delivery = make_delivery(1, 1, 2, 100.0)

    result = optimize(
        road_graph,
        snapping_environment,
        [delivery],
    )

    assert result.total_distance_m == pytest.approx(200.0)


def test_unreachable_stop_is_rejected(
    road_graph,
    snapping_environment,
):
    delivery = make_delivery(1, 5, 1, 100.0)

    with pytest.raises(ValueError, match="feasible reachable"):
        optimize(
            road_graph,
            snapping_environment,
            [delivery],
        )


def test_optional_end_location_is_included(
    road_graph,
    snapping_environment,
):
    delivery = make_delivery(1, 1, 2, 100.0)

    result = optimize(
        road_graph,
        snapping_environment,
        [delivery],
        end_node=4,
    )

    # Start -> node 1 -> node 2 -> node 3 -> node 4.
    assert result.total_distance_m == pytest.approx(400.0)


def test_empty_route_with_end_location_calculates_distance(
    road_graph,
    snapping_environment,
):
    result = optimize(
        road_graph,
        snapping_environment,
        [],
        end_node=3,
    )

    assert result.stops == ()
    assert result.total_distance_m == pytest.approx(300.0)


def test_delivery_over_vehicle_capacity_is_rejected(
    road_graph,
    snapping_environment,
):
    delivery = make_delivery(1, 1, 2, 600.0)

    with pytest.raises(ValueError, match="exceeds vehicle capacity"):
        optimize(
            road_graph,
            snapping_environment,
            [delivery],
            capacity=500.0,
        )


def test_duplicate_delivery_ids_are_rejected(
    road_graph,
    snapping_environment,
):
    deliveries = [
        make_delivery(1, 1, 2, 100.0),
        make_delivery(1, 2, 3, 100.0),
    ]

    with pytest.raises(ValueError, match="IDs must be unique"):
        optimize(
            road_graph,
            snapping_environment,
            deliveries,
        )


def test_invalid_vehicle_capacity_is_rejected(
    road_graph,
    snapping_environment,
):
    with pytest.raises(ValueError, match="greater than zero"):
        optimize(
            road_graph,
            snapping_environment,
            [],
            capacity=0.0,
        )
