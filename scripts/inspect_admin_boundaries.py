import json
import zipfile
from pathlib import Path

archive = Path("data/raw/boundaries/bangladesh_admin_boundaries.zip")

with zipfile.ZipFile(archive) as z:
    for filename in z.namelist():
        if not filename.endswith(".geojson"):
            continue

        print(f"\n{'=' * 65}")
        print(f"FILE: {filename}")

        with z.open(filename) as f:
            data = json.load(f)

        print(f"Features: {len(data.get('features', []))}")

        for feature in data.get("features", []):
            props = feature.get("properties", {})
            values = " ".join(str(v) for v in props.values()).casefold()

            if "dhaka" in values and (
                "north" in values
                or "south" in values
                or "city corporation" in values
                or "dncc" in values
                or "dscc" in values
            ):
                print(json.dumps(props, ensure_ascii=False, indent=2))
