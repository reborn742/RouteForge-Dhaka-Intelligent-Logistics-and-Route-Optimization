
import math

import networkx as nx
import pytest

from app.geospatial.graph import (
    find_nearest_node,
    haversine_distance,
    is_within_operating_area,
)


def build_test_graph() -> nx.MultiDiGraph:
    graph = nx.MultiDiGraph()

    graph.add_node(
        "near",
        x=90.4071,
        y=23.7807,
    )
    graph.add_node(
        "far",
        x=90.5000,
        y=23.8500,
    )
    graph.add_node(
        "other",
        x=90.3500,
        y=23.7000,
    )

    graph.add_edge("near", "far", length=1.0)
    graph.add_edge("far", "other", length=1.0)

    return graph


def test_nearest_node_returns_geographically_nearest_node():
    graph = build_test_graph()

    node_id, distance = find_nearest_node(
        graph,
        latitude=23.7806,
        longitude=90.4070,
    )

    assert node_id == "near"
    assert 0 < distance < 100


def test_nearest_node_returns_haversine_distance():
    graph = build_test_graph()

    node_id, distance = find_nearest_node(
        graph,
        latitude=23.7806,
        longitude=90.4070,
    )

    expected_distance = haversine_distance(
        23.7806,
        90.4070,
        23.7807,
        90.4071,
    )

    assert node_id == "near"
    assert distance == pytest.approx(expected_distance)


@pytest.mark.parametrize(
    ("latitude", "longitude"),
    [
        (91.0, 90.0),
        (-91.0, 90.0),
        (23.0, 181.0),
        (23.0, -181.0),
        (math.nan, 90.0),
        (23.0, math.inf),
    ],
)
def test_nearest_node_rejects_invalid_coordinates(
    latitude: float,
    longitude: float,
):
    graph = build_test_graph()

    with pytest.raises(ValueError):
        find_nearest_node(graph, latitude, longitude)


def test_nearest_node_rejects_empty_graph():
    graph = nx.MultiDiGraph()

    with pytest.raises(ValueError, match="empty road graph"):
        find_nearest_node(graph, 23.7806, 90.4070)


def test_nearest_node_rejects_graph_node_with_missing_coordinates():
    graph = nx.MultiDiGraph()
    graph.add_node("invalid", x=90.4070)

    with pytest.raises(ValueError, match="invalid coordinates"):
        find_nearest_node(graph, 23.7806, 90.4070)


def test_operating_area_rejects_invalid_coordinates():
    assert not is_within_operating_area(
        latitude=91.0,
        longitude=90.4070,
    )
