
from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from pathlib import Path

import networkx as nx
import osmnx as ox
import pyrosm
from pyproj import Geod
from pyrosm import OSM
from shapely.geometry import Point, shape
from shapely.ops import unary_union


ROOT = Path(__file__).resolve().parents[1]

PBF_PATH = (
    ROOT / "data" / "raw" / "osm"
    / "bangladesh" / "bangladesh-latest.osm.pbf"
)

BOUNDARY_PATH = (
    ROOT / "data" / "processed" / "boundaries"
    / "dhaka_city_corporations.geojson"
)

OUTPUT_DIR = ROOT / "data" / "raw" / "osm"
GRAPH_PATH = OUTPUT_DIR / "dhaka_drive.graphml"
METADATA_PATH = OUTPUT_DIR / "dhaka_drive_metadata.json"

BOUNDARY_CODES = ["BD30262500", "BD30262000"]
GEOD = Geod(ellps="WGS84")


def load_boundary():
    data = json.loads(BOUNDARY_PATH.read_text(encoding="utf-8"))

    geometries = [
        shape(feature["geometry"])
        for feature in data["features"]
    ]

    boundary = unary_union(geometries)

    if boundary.is_empty or not boundary.is_valid:
        raise ValueError("Dhaka operating boundary is invalid.")

    return boundary


def validate_graph(graph: nx.MultiDiGraph) -> None:
    if not isinstance(graph, nx.MultiDiGraph):
        raise TypeError(
            f"Expected NetworkX MultiDiGraph, got {type(graph)}"
        )

    if not graph.is_directed():
        raise ValueError("Expected a directed driving graph.")

    if graph.number_of_nodes() == 0:
        raise ValueError("Extracted graph has no nodes.")

    if graph.number_of_edges() == 0:
        raise ValueError("Extracted graph has no edges.")

    for node_id, attributes in graph.nodes(data=True):
        if "x" not in attributes or "y" not in attributes:
            raise ValueError(
                f"Node {node_id} is missing x/y coordinates."
            )

        if not (
            math.isfinite(float(attributes["x"]))
            and math.isfinite(float(attributes["y"]))
        ):
            raise ValueError(
                f"Node {node_id} has invalid coordinates."
            )

    for u, v, key, attributes in graph.edges(
        keys=True, data=True
    ):
        length = attributes.get("length")

        if length is None or not math.isfinite(float(length)):
            raise ValueError(
                f"Edge {(u, v, key)} has invalid length."
            )

        if float(length) <= 0:
            raise ValueError(
                f"Edge {(u, v, key)} has non-positive length."
            )


def get_highway_classes(graph: nx.MultiDiGraph) -> list[str]:
    classes = set()

    for _, _, _, attributes in graph.edges(
        keys=True, data=True
    ):
        highway = attributes.get("highway")

        if isinstance(highway, (list, tuple, set)):
            classes.update(str(item) for item in highway)
        elif highway is not None:
            classes.add(str(highway))

    return sorted(classes)


def main() -> None:
    for path in (PBF_PATH, BOUNDARY_PATH):
        if not path.is_file():
            raise FileNotFoundError(f"Required input missing: {path}")

    # Never silently overwrite an existing dataset.
    if GRAPH_PATH.exists() or METADATA_PATH.exists():
        raise FileExistsError(
            "Dhaka graph output already exists. "
            "Inspect or move the existing files before rerunning."
        )

    boundary = load_boundary()
    west, south, east, north = boundary.bounds

    print("RouteForge — Dhaka road network extraction")
    print(f"PBF: {PBF_PATH}")
    print(f"Boundary: {BOUNDARY_PATH}")
    print(f"Bounds: {boundary.bounds}")
    print(f"Pyrosm: {pyrosm.__version__}")
    print("\nReading driving network from Bangladesh PBF...")

    osm = OSM(
        str(PBF_PATH),
        bounding_box=(west, south, east, north),
        keep_node_info=True,
    )

    graph = osm.get_graph(
        network_type="driving",
        graph_type="networkx",
        direction="oneway",
        retain_all=True,
        simplify=False,
        osmnx_compatible=True,
    )

    if graph is None:
        raise RuntimeError("Pyrosm returned an empty network.")

    print(
        f"Raw graph: {graph.number_of_nodes():,} nodes, "
        f"{graph.number_of_edges():,} edges"
    )

    print("\nClipping graph nodes to the DNCC + DSCC polygon...")

    inside_nodes = [
        node_id
        for node_id, attributes in graph.nodes(data=True)
        if boundary.covers(
            Point(
                float(attributes["x"]),
                float(attributes["y"]),
            )
        )
    ]

    clipped = graph.subgraph(inside_nodes).copy()

    # Remove isolated nodes, which cannot participate in routing.
    clipped.remove_nodes_from(list(nx.isolates(clipped)))

    if clipped.number_of_nodes() == 0:
        raise RuntimeError("No road nodes remain inside the boundary.")

    if clipped.number_of_edges() == 0:
        raise RuntimeError("No road edges remain inside the boundary.")

    validate_graph(clipped)

    weak_components = list(
        nx.weakly_connected_components(clipped)
    )
    strong_components = list(
        nx.strongly_connected_components(clipped)
    )

    largest_weak = max(map(len, weak_components))
    largest_strong = max(map(len, strong_components))

    edge_lengths = [
        float(attributes["length"])
        for _, _, _, attributes in clipped.edges(
            keys=True, data=True
        )
    ]

    boundary_area_m2, boundary_perimeter_m = (
        GEOD.geometry_area_perimeter(boundary)
    )

    metadata = {
        "dataset": "OpenStreetMap Dhaka driving road network",
        "attribution": "© OpenStreetMap contributors",
        "attribution_url": "https://www.openstreetmap.org/copyright",
        "source_pbf": str(PBF_PATH.relative_to(ROOT)),
        "boundary_source": (
            "BBS / OCHA Bangladesh administrative boundaries"
        ),
        "boundary_valid_on": "2023-05-21",
        "boundary_admin_codes": BOUNDARY_CODES,
        "extracted_at_utc": datetime.now(timezone.utc).isoformat(),
        "pyrosm_version": pyrosm.__version__,
        "network_type": "driving",
        "direction": "oneway",
        "simplified": False,
        "retain_all": True,
        "crs": "EPSG:4326",
        "directed": clipped.is_directed(),
        "boundary_bounds_west_south_east_north": list(
            boundary.bounds
        ),
        "boundary_area_km2": abs(boundary_area_m2) / 1_000_000,
        "nodes": clipped.number_of_nodes(),
        "edges": clipped.number_of_edges(),
        "weakly_connected_components": len(weak_components),
        "strongly_connected_components": len(strong_components),
        "largest_weak_component_nodes": largest_weak,
        "largest_weak_component_ratio": (
            largest_weak / clipped.number_of_nodes()
        ),
        "largest_strong_component_nodes": largest_strong,
        "largest_strong_component_ratio": (
            largest_strong / clipped.number_of_nodes()
        ),
        "total_edge_length_m": sum(edge_lengths),
        "highway_classes": get_highway_classes(clipped),
        "clipping_method": (
            "Retained nodes covered by the combined operating "
            "boundary and induced directed subgraph."
        ),
    }

    print("\nSaving Dhaka graph...")
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    ox.save_graphml(clipped, filepath=GRAPH_PATH)

    METADATA_PATH.write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    print("\nEXTRACTION COMPLETE")
    print(f"Graph: {GRAPH_PATH}")
    print(f"Metadata: {METADATA_PATH}")

    print("\nGraph summary:")
    for key, value in metadata.items():
        print(f"{key}: {value}")


if __name__ == "__main__":
    main()
