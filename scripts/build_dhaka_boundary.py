
import json
import zipfile
from pathlib import Path

from shapely.geometry import shape, mapping
from shapely.ops import unary_union
from pyproj import Geod

ROOT = Path(__file__).resolve().parents[1]

ARCHIVE = ROOT / "data/raw/boundaries/bangladesh_admin_boundaries.zip"
OUTPUT_DIR = ROOT / "data/processed/boundaries"
OUTPUT_FILE = OUTPUT_DIR / "dhaka_city_corporations.geojson"

TARGETS = {
    "BD30262500": "Dhaka North City Corporation",
    "BD30262000": "Dhaka South City Corporation",
}

GEOD = Geod(ellps="WGS84")


def main():
    with zipfile.ZipFile(ARCHIVE) as archive:
        with archive.open("bgd_admin3.geojson") as file:
            data = json.load(file)

    selected = []

    for feature in data["features"]:
        properties = feature["properties"]
        code = properties.get("adm3_pcode")

        if code not in TARGETS:
            continue

        geometry = shape(feature["geometry"])

        if not geometry.is_valid:
            geometry = geometry.buffer(0)

        if geometry.is_empty or not geometry.is_valid:
            raise ValueError(
                f"Invalid geometry for {TARGETS[code]}"
            )

        area_m2, perimeter_m = GEOD.geometry_area_perimeter(
            geometry
        )

        print(f"\n{TARGETS[code]}")
        print(f"Code: {code}")
        print(f"Geometry: {geometry.geom_type}")
        print(f"Valid: {geometry.is_valid}")
        print(f"Area: {abs(area_m2) / 1_000_000:.3f} km²")
        print(f"Perimeter: {perimeter_m / 1000:.3f} km")

        selected.append({
            "type": "Feature",
            "properties": {
                "name": TARGETS[code],
                "admin_code": code,
                "source": "BBS / OCHA Bangladesh administrative boundaries",
                "valid_on": properties.get("valid_on"),
                "source_area_sqkm": properties.get("area_sqkm"),
            },
            "geometry": mapping(geometry),
        })

    if len(selected) != 2:
        raise RuntimeError(
            f"Expected 2 corporation boundaries, found {len(selected)}"
        )

    geometries = [
        shape(feature["geometry"])
        for feature in selected
    ]

    combined = unary_union(geometries)

    if not combined.is_valid:
        raise ValueError("Combined boundary is invalid.")

    area_m2, perimeter_m = GEOD.geometry_area_perimeter(combined)

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    output = {
        "type": "FeatureCollection",
        "name": "Dhaka North and South City Corporations",
        "features": [
            {
                "type": "Feature",
                "properties": {
                    "name": "Dhaka North and South City Corporations",
                    "source": "BBS / OCHA Bangladesh administrative boundaries",
                    "admin_codes": list(TARGETS.keys()),
                },
                "geometry": mapping(combined),
            }
        ],
    }

    OUTPUT_FILE.write_text(
        json.dumps(output, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print("\nCOMBINED DHAKA OPERATING BOUNDARY")
    print(f"Geometry: {combined.geom_type}")
    print(f"Valid: {combined.is_valid}")
    print(f"Components: {len(combined.geoms) if hasattr(combined, 'geoms') else 1}")
    print(f"Area: {abs(area_m2) / 1_000_000:.3f} km²")
    print(f"Perimeter: {perimeter_m / 1000:.3f} km")
    print(f"Bounds: {combined.bounds}")
    print(f"\nSaved: {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
