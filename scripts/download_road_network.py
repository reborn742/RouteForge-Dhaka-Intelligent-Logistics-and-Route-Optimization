
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import networkx as nx
import osmnx as ox


ROOT_DIR = Path(__file__).resolve().parents[1]

OUTPUT_DIR = ROOT_DIR / "data" / "raw" / "osm"
CACHE_DIR = ROOT_DIR / "data" / "cache" / "osmnx"

GRAPH_PATH = OUTPUT_DIR / "manhattan_drive.graphml"
METADATA_PATH = OUTPUT_DIR / "manhattan_drive_metadata.json"

# Bounding box: west, south, east, north.
# This is a bounded Manhattan study area, not all of New York City.
BBOX = (
    -74.0200,
    40.7000,
    -73.9500,
    40.7700,
)

NETWORK_TYPE = "drive"


def get_highway_classes(graph: nx.MultiDiGraph) -> list[str]:
    """Return the distinct highway classifications present in the graph."""
    classes: set[str] = set()

    for _, _, _, attributes in graph.edges(keys=True, data=True):
        highway = attributes.get("highway")

        if isinstance(highway, list):
            classes.update(str(item) for item in highway)
        elif highway is not None:
            classes.add(str(highway))

    return sorted(classes)


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)

    ox.settings.use_cache = True
    ox.settings.cache_folder = str(CACHE_DIR)
    ox.settings.log_console = True

    print("Downloading OpenStreetMap driving network...")
    print(f"Bounding box: {BBOX}")
    print(f"Network type: {NETWORK_TYPE}")

    graph = ox.graph_from_bbox(
        bbox=BBOX,
        network_type=NETWORK_TYPE,
        simplify=True,
        retain_all=False,
    )

    if graph.number_of_nodes() == 0 or graph.number_of_edges() == 0:
        raise RuntimeError("The downloaded road graph is empty.")

    if not graph.is_directed():
        raise RuntimeError("Expected a directed driving-road graph.")

    weak_components = list(
        nx.weakly_connected_components(graph)
    )
    strong_components = list(
        nx.strongly_connected_components(graph)
    )

    largest_component_size = max(
        len(component) for component in weak_components
    )

    edge_lengths = [
        float(attributes["length"])
        for _, _, _, attributes in graph.edges(keys=True, data=True)
        if "length" in attributes
    ]

    if not edge_lengths:
        raise RuntimeError("No road-edge length attributes were found.")

    metadata = {
        "dataset": "OpenStreetMap road network",
        "attribution": "© OpenStreetMap contributors",
        "attribution_url": "https://www.openstreetmap.org/copyright",
        "downloaded_at_utc": datetime.now(timezone.utc).isoformat(),
        "osmnx_version": ox.__version__,
        "network_type": NETWORK_TYPE,
        "bounding_box_west_south_east_north": list(BBOX),
        "simplified": True,
        "retain_all": False,
        "crs": str(graph.graph.get("crs")),
        "directed": graph.is_directed(),
        "nodes": graph.number_of_nodes(),
        "edges": graph.number_of_edges(),
        "weakly_connected_components": len(weak_components),
        "strongly_connected_components": len(strong_components),
        "largest_weak_component_nodes": largest_component_size,
        "largest_weak_component_ratio": (
            largest_component_size / graph.number_of_nodes()
        ),
        "total_edge_length_m": sum(edge_lengths),
        "edge_length_attribute_count": len(edge_lengths),
        "highway_classes": get_highway_classes(graph),
    }

    print("Saving road graph...")
    ox.save_graphml(graph, filepath=GRAPH_PATH)

    METADATA_PATH.write_text(
        json.dumps(metadata, indent=2),
        encoding="utf-8",
    )

    print("\nRoad network downloaded successfully.")
    print(f"Graph: {GRAPH_PATH}")
    print(f"Metadata: {METADATA_PATH}")
    print("\nGraph summary:")

    for key, value in metadata.items():
        print(f"{key}: {value}")


if __name__ == "__main__":
    main()
