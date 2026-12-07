
from pathlib import Path

import osmium
from shapely.geometry import Polygon
from pyproj import Geod

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PBF_PATH = (
    PROJECT_ROOT
    / "data"
    / "raw"
    / "osm"
    / "bangladesh"
    / "bangladesh-latest.osm.pbf"
)

TARGET_RELATION_ID = 13663697
GEOD = Geod(ellps="WGS84")


class AreaInspector(osmium.SimpleHandler):
    def __init__(self):
        super().__init__()
        self.geometry = None

    def area(self, area):
        if area.from_way() or area.orig_id() != TARGET_RELATION_ID:
            return

        for ring in area.outer_rings():
            coordinates = [
                (node.location.lon, node.location.lat)
                for node in ring
                if node.location.valid()
            ]

            if coordinates:
                self.geometry = Polygon(coordinates)
                break


def main():
    inspector = AreaInspector()
    inspector.apply_file(str(PBF_PATH), locations=True)

    if inspector.geometry is None:
        raise RuntimeError("Dhaka Metropolitan geometry not found.")

    polygon = inspector.geometry
    min_lon, min_lat, max_lon, max_lat = polygon.bounds
    centroid = polygon.centroid
    area_m2, perimeter_m = GEOD.geometry_area_perimeter(polygon)

    print("\nDHaka METROPOLITAN BOUNDARY REPORT")
    print("-" * 45)
    print(f"Polygon valid: {polygon.is_valid}")
    print(f"Polygon area: {abs(area_m2) / 1_000_000:.2f} km²")
    print(f"Perimeter: {perimeter_m / 1000:.2f} km")
    print(f"Coordinates: {len(polygon.exterior.coords)}")
    print("\nBounding box:")
    print(f"West:  {min_lon:.6f}")
    print(f"South: {min_lat:.6f}")
    print(f"East:  {max_lon:.6f}")
    print(f"North: {max_lat:.6f}")
    print("\nCentroid:")
    print(f"Longitude: {centroid.x:.6f}")
    print(f"Latitude:  {centroid.y:.6f}")


if __name__ == "__main__":
    main()
