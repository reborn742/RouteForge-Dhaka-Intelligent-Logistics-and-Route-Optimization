
from __future__ import annotations

import json
import math
from pathlib import Path
from collections import Counter

import networkx as nx
import osmnx as ox
from shapely.geometry import Point, shape, box


ROOT = Path(__file__).resolve().parents[1]

GRAPH_PATH = ROOT / "data/raw/osm/dhaka_drive.graphml"
BOUNDARY_PATH = (
    ROOT / "data/processed/boundaries/dhaka_city_corporations.geojson"
)
METADATA_PATH = ROOT / "data/raw/osm/dhaka_drive_metadata.json"


def main() -> None:
    for path in (GRAPH_PATH, BOUNDARY_PATH, METADATA_PATH):
        if not path.is_file():
            raise FileNotFoundError(path)

    metadata = json.loads(
        METADATA_PATH.read_text(encoding="utf-8")
    )

    boundary_data = json.loads(
        BOUNDARY_PATH.read_text(encoding="utf-8")
    )

    boundary = shape(
        boundary_data["features"][0]["geometry"]
    )

    print("Loading saved Dhaka GraphML...")
    graph = ox.load_graphml(filepath=GRAPH_PATH)

    print("\nGRAPHML ROUND-TRIP")
    print("Graph type:", type(graph).__name__)
    print("Directed:", graph.is_directed())
    print("Nodes:", graph.number_of_nodes())
    print("Edges:", graph.number_of_edges())

    assert isinstance(graph, nx.MultiDiGraph)
    assert graph.is_directed()
    assert graph.number_of_nodes() == metadata["nodes"]
    assert graph.number_of_edges() == metadata["edges"]

    print("\nNODE VALIDATION")
    outside_nodes = 0
    invalid_nodes = 0

    for node_id, attrs in graph.nodes(data=True):
        try:
            x = float(attrs["x"])
            y = float(attrs["y"])

            if not math.isfinite(x) or not math.isfinite(y):
                invalid_nodes += 1
            elif not boundary.covers(Point(x, y)):
                outside_nodes += 1

        except (KeyError, TypeError, ValueError):
            invalid_nodes += 1

    print("Nodes outside boundary:", outside_nodes)
    print("Nodes with invalid coordinates:", invalid_nodes)

    assert outside_nodes == 0
    assert invalid_nodes == 0

    print("\nEDGE VALIDATION")
    invalid_lengths = 0
    missing_lengths = 0
    highway_counts = Counter()
    attribute_counts = Counter()
    oneway_values = Counter()

    for u, v, key, attrs in graph.edges(
        keys=True, data=True
    ):
        attribute_counts.update(attrs.keys())

        length = attrs.get("length")

        if length is None:
            missing_lengths += 1
        else:
            try:
                value = float(length)
                if not math.isfinite(value) or value <= 0:
                    invalid_lengths += 1
            except (TypeError, ValueError):
                invalid_lengths += 1

        highway = attrs.get("highway")
        if isinstance(highway, (list, tuple)):
            highway_counts.update(map(str, highway))
        elif highway is not None:
            highway_counts[str(highway)] += 1

        if "oneway" in attrs:
            oneway_values[str(attrs["oneway"])] += 1

    print("Missing edge lengths:", missing_lengths)
    print("Invalid edge lengths:", invalid_lengths)
    print("Edge attribute keys:", sorted(attribute_counts))
    print("Highway classifications:", dict(highway_counts))
    print("Oneway attribute values:", dict(oneway_values))

    assert missing_lengths == 0
    assert invalid_lengths == 0

    print("\nCONNECTIVITY")
    weak = list(nx.weakly_connected_components(graph))
    strong = list(nx.strongly_connected_components(graph))

    largest_weak = max(map(len, weak))
    largest_strong = max(map(len, strong))

    print("Weak components:", len(weak))
    print("Strong components:", len(strong))
    print(
        "Largest weak component:",
        f"{largest_weak:,}",
        f"({largest_weak / graph.number_of_nodes():.2%})",
    )
    print(
        "Largest strong component:",
        f"{largest_strong:,}",
        f"({largest_strong / graph.number_of_nodes():.2%})",
    )

    print("\nGRAPH METADATA")
    print("CRS:", graph.graph.get("crs"))
    print("Graph attributes:", sorted(graph.graph.keys()))

    print("\nVALIDATION SUMMARY")
    print("GraphML round-trip: PASS")
    print("Directed graph: PASS")
    print("Boundary containment: PASS")
    print("Edge lengths: PASS")
    print("Connectivity: INSPECTED")
    print("One-way attributes: INSPECTED")


if __name__ == "__main__":
    main()
