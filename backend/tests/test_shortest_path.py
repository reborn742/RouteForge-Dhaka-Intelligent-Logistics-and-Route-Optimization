
import networkx as nx
import pytest

from app.algorithms.shortest_path.engine import (
    astar,
    dijkstra,
    edge_length,
)


def build_graph():
    graph = nx.MultiDiGraph()

    graph.add_node("A", x=90.4000, y=23.7800)
    graph.add_node("B", x=90.4010, y=23.7800)
    graph.add_node("C", x=90.4020, y=23.7800)
    graph.add_node("D", x=90.4030, y=23.7800)

    graph.add_edge("A", "B", length=100.0)
    graph.add_edge("B", "C", length=100.0)
    graph.add_edge("A", "C", length=300.0)

    return graph


@pytest.mark.parametrize("algorithm", [dijkstra, astar])
def test_finds_shortest_directed_path(algorithm):
    graph = build_graph()

    result = algorithm(graph, "A", "C")

    assert result["path"] == ["A", "B", "C"]
    assert result["distance_m"] == pytest.approx(200.0)
    assert result["explored_nodes"] >= 1
    assert result["execution_time_ms"] >= 0


def test_route_respects_direction():
    graph = build_graph()

    with pytest.raises(nx.NetworkXNoPath):
        dijkstra(graph, "C", "A")


def test_parallel_edges_use_shortest_length():
    graph = nx.MultiDiGraph()

    graph.add_edge("A", "B", key=0, length=100.0)
    graph.add_edge("A", "B", key=1, length=40.0)

    assert edge_length(graph, "A", "B") == 40.0


def test_parallel_edge_with_missing_length_is_rejected():
    graph = nx.MultiDiGraph()

    graph.add_edge("A", "B", key=0, length=100.0)
    graph.add_edge("A", "B", key=1)

    with pytest.raises(ValueError, match="no valid length"):
        edge_length(graph, "A", "B")


def test_parallel_edge_with_invalid_length_is_rejected():
    graph = nx.MultiDiGraph()

    graph.add_edge("A", "B", key=0, length=100.0)
    graph.add_edge("A", "B", key=1, length=float("nan"))

    with pytest.raises(ValueError, match="finite positive"):
        edge_length(graph, "A", "B")


def test_unreachable_destination_raises_no_path():
    graph = build_graph()

    with pytest.raises(nx.NetworkXNoPath):
        dijkstra(graph, "A", "D")


def test_start_equal_to_goal_returns_single_node_path():
    graph = build_graph()

    result = dijkstra(graph, "A", "A")

    assert result["path"] == ["A"]
    assert result["distance_m"] == 0.0
    assert result["path"] == ["A"]


def test_missing_start_node_is_rejected():
    graph = build_graph()

    with pytest.raises(ValueError, match="Start node"):
        dijkstra(graph, "missing", "A")


def test_equal_priority_nodes_with_different_types_are_supported():
    graph = nx.MultiDiGraph()

    graph.add_node("start", x=90.4000, y=23.7800)
    graph.add_node(1, x=90.4001, y=23.7800)
    graph.add_node("goal", x=90.4002, y=23.7800)

    graph.add_edge("start", 1, length=20.0)
    graph.add_edge("start", "goal", length=30.0)
    graph.add_edge(1, "goal", length=20.0)

    result = dijkstra(graph, "start", "goal")

    assert result["path"] == ["start", "goal"]
    assert result["distance_m"] == 30.0
