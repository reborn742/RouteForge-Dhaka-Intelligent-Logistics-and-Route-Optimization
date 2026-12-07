
import networkx as nx
import pytest

from app.geospatial.graph import (
    get_astar_heuristic_scale,
    haversine_distance,
    validate_road_graph,
)


def valid_graph():
    graph = nx.MultiDiGraph()

    graph.add_node("A", x=90.4000, y=23.7800)
    graph.add_node("B", x=90.4001, y=23.7800)
    graph.add_edge("A", "B", length=20.0)

    return graph


def test_valid_graph_passes_validation():
    validate_road_graph(valid_graph())


def test_empty_graph_is_rejected():
    with pytest.raises(ValueError, match="no nodes"):
        validate_road_graph(nx.MultiDiGraph())


def test_undirected_graph_is_rejected():
    graph = nx.MultiGraph()
    graph.add_node("A", x=90.4, y=23.78)
    graph.add_node("B", x=90.4001, y=23.78)
    graph.add_edge("A", "B", length=20.0)

    with pytest.raises(ValueError, match="MultiDiGraph"):
        validate_road_graph(graph)


def test_missing_node_coordinates_are_rejected():
    graph = valid_graph()
    graph.nodes["B"].pop("x")

    with pytest.raises(ValueError, match="invalid coordinates"):
        validate_road_graph(graph)


def test_non_finite_node_coordinates_are_rejected():
    graph = valid_graph()
    graph.nodes["B"]["x"] = float("nan")

    with pytest.raises(ValueError, match="invalid coordinates"):
        validate_road_graph(graph)


def test_missing_edge_length_is_rejected():
    graph = valid_graph()
    graph["A"]["B"][0].pop("length")

    with pytest.raises(ValueError, match="no valid length"):
        validate_road_graph(graph)


@pytest.mark.parametrize(
    "length",
    [0.0, -1.0, float("nan"), float("inf")],
)
def test_invalid_edge_lengths_are_rejected(length):
    graph = valid_graph()
    graph["A"]["B"][0]["length"] = length

    with pytest.raises(ValueError, match="finite positive"):
        validate_road_graph(graph)


def test_edge_shorter_than_straight_line_distance_uses_safe_heuristic():
    graph = valid_graph()
    graph["A"]["B"][0]["length"] = 1.0

    validate_road_graph(graph)

    straight_distance = haversine_distance(
        graph.nodes["A"]["y"],
        graph.nodes["A"]["x"],
        graph.nodes["B"]["y"],
        graph.nodes["B"]["x"],
    )

    edge_length = graph["A"]["B"][0]["length"]
    expected_ratio = edge_length / straight_distance

    heuristic_scale = get_astar_heuristic_scale(graph)

    assert straight_distance > edge_length
    assert 0 < heuristic_scale < expected_ratio
    assert heuristic_scale <= 1.0


def test_heuristic_scale_is_cached_after_validation():
    graph = valid_graph()

    validate_road_graph(graph)

    first_scale = get_astar_heuristic_scale(graph)
    second_scale = get_astar_heuristic_scale(graph)

    assert first_scale == second_scale
