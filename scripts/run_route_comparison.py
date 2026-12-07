
from __future__ import annotations

import json
import math
from pathlib import Path

import networkx as nx
import osmnx as ox

from app.algorithms.shortest_path.engine import astar, dijkstra


ROOT_DIR = Path(__file__).resolve().parents[1]

GRAPH_PATH = ROOT_DIR / "data" / "raw" / "osm" / "manhattan_drive.graphml"
OUTPUT_PATH = ROOT_DIR / "data" / "processed" / "route_comparison.json"

START = {
    "name": "Columbus Circle",
    "latitude": 40.7681,
    "longitude": -73.9819,
}

END = {
    "name": "Wall Street",
    "latitude": 40.7060,
    "longitude": -74.0086,
}


def haversine_distance(
    latitude_a: float,
    longitude_a: float,
    latitude_b: float,
    longitude_b: float,
) -> float:
    """Calculate great-circle distance between two coordinates in meters."""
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


def find_nearest_node(
    graph: nx.MultiDiGraph,
    latitude: float,
    longitude: float,
) -> int:
    """Find the geographically nearest node using Haversine distance."""
    nearest_node = None
    minimum_distance = math.inf

    for node_id, attributes in graph.nodes(data=True):
        node_latitude = float(attributes["y"])
        node_longitude = float(attributes["x"])

        distance = haversine_distance(
            latitude,
            longitude,
            node_latitude,
            node_longitude,
        )

        if distance < minimum_distance:
            minimum_distance = distance
            nearest_node = node_id

    if nearest_node is None:
        raise RuntimeError("The road graph contains no nodes.")

    return nearest_node


def main() -> None:
    if not GRAPH_PATH.exists():
        raise FileNotFoundError(
            f"Road graph not found: {GRAPH_PATH}"
        )

    print("Loading the real OpenStreetMap road graph...")

    graph = ox.load_graphml(GRAPH_PATH)

    if not graph.is_directed():
        raise RuntimeError("Expected a directed road network.")

    if graph.number_of_nodes() == 0:
        raise RuntimeError("The road network contains no nodes.")

    print(f"Loaded {graph.number_of_nodes():,} nodes.")
    print(f"Loaded {graph.number_of_edges():,} directed edges.")

    start_node = find_nearest_node(
        graph,
        START["latitude"],
        START["longitude"],
    )

    end_node = find_nearest_node(
        graph,
        END["latitude"],
        END["longitude"],
    )

    print("\nSnapped locations:")
    print(f"Start: {START['name']} -> node {start_node}")
    print(f"End:   {END['name']} -> node {end_node}")

    print("\nRunning Dijkstra...")
    dijkstra_result = dijkstra(
        graph,
        start_node,
        end_node,
    )

    print("Running A*...")
    astar_result = astar(
        graph,
        start_node,
        end_node,
    )

    dijkstra_distance = dijkstra_result["distance_m"]
    astar_distance = astar_result["distance_m"]

    if not math.isclose(
        dijkstra_distance,
        astar_distance,
        rel_tol=1e-9,
        abs_tol=1e-6,
    ):
        raise RuntimeError(
            "Dijkstra and A* returned different shortest distances."
        )

    route_coordinates = [
        {
            "latitude": float(graph.nodes[node]["y"]),
            "longitude": float(graph.nodes[node]["x"]),
        }
        for node in astar_result["path"]
    ]

    result = {
        "network": {
            "source": "OpenStreetMap",
            "attribution": "© OpenStreetMap contributors",
            "attribution_url": "https://www.openstreetmap.org/copyright",
            "graph_file": str(GRAPH_PATH.relative_to(ROOT_DIR)),
            "nodes": graph.number_of_nodes(),
            "directed_edges": graph.number_of_edges(),
        },
        "origin": {
            **START,
            "snapped_node": int(start_node),
        },
        "destination": {
            **END,
            "snapped_node": int(end_node),
        },
        "route": {
            "distance_m": astar_distance,
            "distance_km": astar_distance / 1000,
            "node_count": len(astar_result["path"]),
            "coordinates": route_coordinates,
        },
        "algorithm_comparison": [
            dijkstra_result,
            astar_result,
        ],
    }

    OUTPUT_PATH.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    OUTPUT_PATH.write_text(
        json.dumps(result, indent=2),
        encoding="utf-8",
    )

    print("\n========== ROUTEFORGE ROUTING RESULTS ==========")

    for algorithm_result in (
        dijkstra_result,
        astar_result,
    ):
        print(f"\n{algorithm_result['algorithm']}")

        print(
            f"Distance: "
            f"{algorithm_result['distance_m'] / 1000:.3f} km"
        )

        print(
            f"Explored nodes: "
            f"{algorithm_result['explored_nodes']:,}"
        )

        print(
            f"Execution time: "
            f"{algorithm_result['execution_time_ms']:.3f} ms"
        )

    print("\nBoth algorithms returned equal shortest distances.")
    print(f"Route saved to: {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
