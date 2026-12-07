
from __future__ import annotations

import math
from pathlib import Path

import networkx as nx
import osmnx as ox

from app.algorithms.shortest_path.engine import (
    astar,
    dijkstra,
    edge_length,
    haversine_distance,
)


ROOT = Path(__file__).resolve().parents[1]

GRAPH_PATH = ROOT / "data/raw/osm/dhaka_drive.graphml"

DISTANCE_ABS_TOLERANCE_M = 0.001


def nearest_node(
    graph: nx.MultiDiGraph,
    candidates: set,
    longitude: float,
    latitude: float,
):
    """Find the nearest candidate node to a target coordinate."""
    return min(
        candidates,
        key=lambda node: haversine_distance(
            latitude,
            longitude,
            float(graph.nodes[node]["y"]),
            float(graph.nodes[node]["x"]),
        ),
    )


def route_distance(
    graph: nx.MultiDiGraph,
    path: list,
) -> float:
    """Recalculate a route's cost using the engine's edge-weight rule."""
    return sum(
        edge_length(graph, source, target)
        for source, target in zip(path, path[1:])
    )


def validate_path(
    graph: nx.MultiDiGraph,
    path: list,
) -> None:
    if not path:
        raise AssertionError("The returned path is empty.")

    for source, target in zip(path, path[1:]):
        if not graph.has_edge(source, target):
            raise AssertionError(
                f"Path uses a nonexistent directed edge: "
                f"{source} -> {target}"
            )


def inspect_heuristic(graph: nx.MultiDiGraph) -> None:
    """Check whether straight-line node distances exceed edge weights."""
    violations = 0
    maximum_excess_m = 0.0

    for source, target, key, attributes in graph.edges(
        keys=True,
        data=True,
    ):
        length = float(attributes["length"])

        straight_distance = haversine_distance(
            float(graph.nodes[source]["y"]),
            float(graph.nodes[source]["x"]),
            float(graph.nodes[target]["y"]),
            float(graph.nodes[target]["x"]),
        )

        excess = straight_distance - length

        if excess > 0.001:
            violations += 1
            maximum_excess_m = max(maximum_excess_m, excess)

    print("\nA* HEURISTIC CHECK")
    print("Edges checked:", graph.number_of_edges())
    print("Edges where straight distance exceeds edge length:", violations)
    print(f"Maximum excess: {maximum_excess_m:.6f} m")

    if violations:
        print(
            "WARNING: The Haversine heuristic may not be admissible "
            "for every edge. A* optimality needs further investigation."
        )
    else:
        print("No heuristic lower-bound violations detected.")


def inspect_oneway(graph: nx.MultiDiGraph) -> None:
    one_way_edges = 0
    reverse_counterparts = 0

    for source, target, key, attributes in graph.edges(
        keys=True,
        data=True,
    ):
        if str(attributes.get("oneway", "")).lower() == "true":
            one_way_edges += 1

            if graph.has_edge(target, source):
                reverse_counterparts += 1

    print("\nONE-WAY EDGE INSPECTION")
    print("Edges marked oneway=True:", one_way_edges)
    print(
        "With a reverse directed edge also present:",
        reverse_counterparts,
    )
    print(
        "Note: a reverse edge may belong to a separately mapped road "
        "or parallel connection; this count is diagnostic."
    )


def main() -> None:
    if not GRAPH_PATH.is_file():
        raise FileNotFoundError(GRAPH_PATH)

    print("Loading Dhaka road network...")
    graph = ox.load_graphml(filepath=GRAPH_PATH)

    if not isinstance(graph, nx.MultiDiGraph):
        raise TypeError(f"Unexpected graph type: {type(graph)}")

    if not graph.is_directed():
        raise ValueError("Dhaka graph must be directed.")

    print(f"Nodes: {graph.number_of_nodes():,}")
    print(f"Edges: {graph.number_of_edges():,}")

    print("\nFinding largest strongly connected component...")
    components = list(nx.strongly_connected_components(graph))
    largest_component = max(components, key=len)

    print(f"Strong components: {len(components):,}")
    print(f"Largest component: {len(largest_component):,} nodes")

    longitudes = [
        float(graph.nodes[node]["x"])
        for node in largest_component
    ]
    latitudes = [
        float(graph.nodes[node]["y"])
        for node in largest_component
    ]

    west = min(longitudes)
    east = max(longitudes)
    south = min(latitudes)
    north = max(latitudes)

    def target(x_fraction: float, y_fraction: float):
        return (
            west + (east - west) * x_fraction,
            south + (north - south) * y_fraction,
        )

    targets = {
        "West": target(0.10, 0.50),
        "East": target(0.90, 0.50),
        "South": target(0.50, 0.10),
        "North": target(0.50, 0.90),
        "Center": target(0.50, 0.50),
    }

    selected = {
        name: nearest_node(
            graph,
            largest_component,
            longitude,
            latitude,
        )
        for name, (longitude, latitude) in targets.items()
    }

    print("\nSELECTED TEST NODES")
    for name, node in selected.items():
        attrs = graph.nodes[node]
        print(
            f"{name}: node={node}, "
            f"lat={float(attrs['y']):.6f}, "
            f"lon={float(attrs['x']):.6f}"
        )

    route_pairs = [
        ("West", "East"),
        ("South", "North"),
        ("West", "Center"),
    ]

    print("\nRUNNING ROUTING COMPARISONS")

    for start_name, end_name in route_pairs:
        start = selected[start_name]
        goal = selected[end_name]

        print(f"\n{start_name} -> {end_name}")

        if start == goal:
            raise AssertionError("Test endpoints resolved to the same node.")

        dijkstra_result = dijkstra(graph, start, goal)
        astar_result = astar(graph, start, goal)

        validate_path(graph, dijkstra_result["path"])
        validate_path(graph, astar_result["path"])

        dijkstra_distance = route_distance(
            graph,
            dijkstra_result["path"],
        )
        astar_distance = route_distance(
            graph,
            astar_result["path"],
        )

        if not math.isclose(
            dijkstra_result["distance_m"],
            dijkstra_distance,
            rel_tol=1e-9,
            abs_tol=DISTANCE_ABS_TOLERANCE_M,
        ):
            raise AssertionError("Dijkstra distance does not match its path.")

        if not math.isclose(
            astar_result["distance_m"],
            astar_distance,
            rel_tol=1e-9,
            abs_tol=DISTANCE_ABS_TOLERANCE_M,
        ):
            raise AssertionError("A* distance does not match its path.")

        if not math.isclose(
            dijkstra_distance,
            astar_distance,
            rel_tol=1e-9,
            abs_tol=DISTANCE_ABS_TOLERANCE_M,
        ):
            raise AssertionError(
                "Dijkstra and A* returned different route distances."
            )

        print(
            f"Dijkstra: {dijkstra_distance / 1000:.3f} km | "
            f"{dijkstra_result['explored_nodes']:,} explored | "
            f"{dijkstra_result['execution_time_ms']:.2f} ms"
        )
        print(
            f"A*:       {astar_distance / 1000:.3f} km | "
            f"{astar_result['explored_nodes']:,} explored | "
            f"{astar_result['execution_time_ms']:.2f} ms"
        )
        print(
            f"Path nodes: Dijkstra={len(dijkstra_result['path']):,}, "
            f"A*={len(astar_result['path']):,}"
        )
        print("Directed path validation: PASS")
        print("Distance comparison: PASS")

    inspect_heuristic(graph)
    inspect_oneway(graph)

    print("\nROUTING VALIDATION COMPLETED")
    print("All three route comparisons passed.")
    print("The saved Dhaka graph was not modified.")


if __name__ == "__main__":
    main()
