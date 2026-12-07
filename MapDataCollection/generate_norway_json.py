import json
import requests
import geopandas as gpd
import xml.etree.ElementTree as ET

from io import BytesIO
from pathlib import Path


# --------------------------------------------------
# Configuration
# --------------------------------------------------

WFS_URL = (
    "https://wfs.geonorge.no/skwms1/"
    "wfs.administrative_enheter"
)

COUNTIES_OUTPUT_FILE = "fylker.json"
MUNICIPALITIES_OUTPUT_FILE = "kommuner.json"

# These dimensions define the coordinate system used for the SVG paths.
# You can use them as the SVG viewBox in your JavaScript/frontend.
SVG_WIDTH = 1200
SVG_HEIGHT = 1400
PADDING = 30

# Suitable projection for displaying all of Norway.
TARGET_CRS = "EPSG:3035"


# --------------------------------------------------
# Helpers
# --------------------------------------------------

def local_name(tag):
    """Remove XML namespace from a tag."""
    return tag.split("}")[-1]


def find_column(gdf, candidates):
    """Find a column without depending on capitalization."""
    columns = {
        col.lower().replace("_", ""): col
        for col in gdf.columns
    }

    for candidate in candidates:
        key = candidate.lower().replace("_", "")

        if key in columns:
            return columns[key]

    return None


def normalize_code(value, length):
    """Normalize administrative codes to strings."""
    return str(value).split(".")[0].zfill(length)


# --------------------------------------------------
# 1. Find WFS layers
# --------------------------------------------------

def get_layers():
    print("Fetching WFS capabilities...")

    response = requests.get(
        WFS_URL,
        params={
            "service": "WFS",
            "version": "2.0.0",
            "request": "GetCapabilities"
        },
        timeout=60
    )
    response.raise_for_status()

    root = ET.fromstring(response.content)

    layers = {}

    for feature in root.iter():
        if local_name(feature.tag) != "FeatureType":
            continue

        properties = {
            local_name(child.tag): child.text
            for child in feature
        }

        name = properties.get("Name", "")
        title = properties.get("Title", "")

        description = f"{name} {title}".lower()

        if "kommune" in description:
            layers["municipalities"] = name

        elif "fylke" in description:
            layers["counties"] = name

    if "municipalities" not in layers:
        raise RuntimeError(
            "Municipality layer not found. "
            "Inspect the WFS capabilities."
        )

    if "counties" not in layers:
        raise RuntimeError(
            "County layer not found. "
            "Inspect the WFS capabilities."
        )

    print("Municipality layer:", layers["municipalities"])
    print("County layer:", layers["counties"])

    return layers


# --------------------------------------------------
# 2. Download a WFS layer
# --------------------------------------------------

def download_layer(layer_name):
    print(f"Downloading {layer_name}...")

    response = requests.get(
        WFS_URL,
        params={
            "service": "WFS",
            "version": "2.0.0",
            "request": "GetFeature",
            "typeNames": layer_name,
            "srsName": TARGET_CRS,
            "count": 10000
        },
        timeout=180
    )

    response.raise_for_status()

    if b"ExceptionReport" in response.content[:2000]:
        raise RuntimeError(response.text[:2000])

    gdf = gpd.read_file(BytesIO(response.content))

    if gdf.empty:
        raise RuntimeError(f"No features returned for {layer_name}")

    if gdf.crs is None:
        raise RuntimeError(f"No CRS found for {layer_name}")

    return gdf.to_crs(TARGET_CRS)


# --------------------------------------------------
# 3. Prepare municipality and county data
# --------------------------------------------------

def prepare_data(municipalities, counties):

    # Find municipality fields.
    municipality_code_col = find_column(
        municipalities,
        ["kommunenummer", "kommunenr"]
    )

    municipality_name_col = find_column(
        municipalities,
        ["kommunenavn", "navn"]
    )

    municipality_county_col = find_column(
        municipalities,
        ["fylkesnummer", "fylkesnr"]
    )

    # Find county fields.
    county_code_col = find_column(
        counties,
        ["fylkesnummer", "fylkesnr"]
    )

    county_name_col = find_column(
        counties,
        ["fylkesnavn", "navn"]
    )

    if not municipality_code_col:
        raise RuntimeError(
            "Municipality code column not found. "
            f"Available: {list(municipalities.columns)}"
        )

    if not county_code_col:
        raise RuntimeError(
            "County code column not found. "
            f"Available: {list(counties.columns)}"
        )

    if not county_name_col:
        raise RuntimeError("County name column not found.")

    # Standardize municipality information.
    municipalities["municipality_code"] = (
        municipalities[municipality_code_col]
        .apply(lambda x: normalize_code(x, 4))
    )

    municipalities["municipality_name"] = (
        municipalities[municipality_name_col].astype(str)
        if municipality_name_col
        else municipalities["municipality_code"]
    )

    # Standardize county information.
    counties["county_code"] = (
        counties[county_code_col]
        .apply(lambda x: normalize_code(x, 2))
    )

    counties["county_name"] = counties[county_name_col].astype(str)

    # Map county codes to county names.
    county_names = dict(
        zip(
            counties["county_code"],
            counties["county_name"]
        )
    )

    # Municipality -> county relationship.
    if municipality_county_col:
        print("Using official municipality county codes.")

        municipalities["county_code"] = (
            municipalities[municipality_county_col]
            .apply(lambda x: normalize_code(x, 2))
        )

    else:
        print(
            "No county code found in municipality data. "
            "Using spatial matching."
        )

        # Find which county contains each municipality.
        points = municipalities.copy()
        points["geometry"] = points.geometry.representative_point()

        matched = gpd.sjoin(
            points,
            counties[["county_code", "geometry"]],
            how="left",
            predicate="within"
        )

        municipalities["county_code"] = matched["county_code"].values

    municipalities["county_name"] = (
        municipalities["county_code"].map(county_names)
    )

    if municipalities["county_code"].isna().any():
        raise RuntimeError(
            "Some municipalities could not be assigned to a county."
        )

    print(
        f"Prepared {len(municipalities)} municipalities "
        f"and {len(counties)} counties."
    )

    return municipalities, counties


# --------------------------------------------------
# 4. Create one shared coordinate transform
# --------------------------------------------------

def create_transform(municipalities, counties):
    """
    Create a coordinate transform shared by both datasets.

    This is important: a municipality path and its county path must use
    exactly the same scale and offsets to line up when drawn together.
    """

    min_x = min(
        municipalities.total_bounds[0],
        counties.total_bounds[0]
    )
    min_y = min(
        municipalities.total_bounds[1],
        counties.total_bounds[1]
    )
    max_x = max(
        municipalities.total_bounds[2],
        counties.total_bounds[2]
    )
    max_y = max(
        municipalities.total_bounds[3],
        counties.total_bounds[3]
    )

    map_width = SVG_WIDTH - 2 * PADDING
    map_height = SVG_HEIGHT - 2 * PADDING

    geographic_width = max_x - min_x
    geographic_height = max_y - min_y

    scale = min(
        map_width / geographic_width,
        map_height / geographic_height
    )

    rendered_width = geographic_width * scale
    rendered_height = geographic_height * scale

    offset_x = (SVG_WIDTH - rendered_width) / 2
    offset_y = (SVG_HEIGHT - rendered_height) / 2

    def transform(x, y):
        svg_x = offset_x + (x - min_x) * scale

        # SVG's y-axis points down, so invert the projected y coordinate.
        svg_y = (
            SVG_HEIGHT
            - offset_y
            - (y - min_y) * scale
        )

        return svg_x, svg_y

    return transform


# --------------------------------------------------
# 5. Convert polygons to SVG path data
# --------------------------------------------------

def polygon_to_svg_path(geometry, transform):
    """Convert a Polygon or MultiPolygon into an SVG path string."""

    if geometry is None or geometry.is_empty:
        return ""

    if geometry.geom_type == "Polygon":
        polygons = [geometry]

    elif geometry.geom_type == "MultiPolygon":
        polygons = list(geometry.geoms)

    elif hasattr(geometry, "geoms"):
        polygons = [
            part
            for part in geometry.geoms
            if part.geom_type == "Polygon"
        ]

    else:
        return ""

    paths = []

    for polygon in polygons:
        # Include exterior and interior rings (holes).
        rings = [
            polygon.exterior,
            *polygon.interiors
        ]

        for ring in rings:
            points = [
                transform(x, y)
                for x, y in ring.coords
            ]

            if not points:
                continue

            path = (
                f"M {points[0][0]:.2f} "
                f"{points[0][1]:.2f} "
            )

            path += " ".join(
                f"L {x:.2f} {y:.2f}"
                for x, y in points[1:]
            )

            path += " Z"
            paths.append(path)

    return " ".join(paths)


# --------------------------------------------------
# 6. Export the two JSON files
# --------------------------------------------------

def export_json(municipalities, counties):
    print("Converting geometries to SVG paths...")

    # Both files use the same transform, so their paths align perfectly.
    transform = create_transform(municipalities, counties)

    metadata = {
        "crs": TARGET_CRS,
        "viewBox": f"0 0 {SVG_WIDTH} {SVG_HEIGHT}",
        "width": SVG_WIDTH,
        "height": SVG_HEIGHT
    }

    county_features = []

    for _, row in counties.iterrows():
        code = row["county_code"]
        name = str(row["county_name"])

        county_features.append({
            "id": f"fylke-{code}",
            "code": code,
            "name": name,
            "path": polygon_to_svg_path(row.geometry, transform)
        })

    municipality_features = []

    for _, row in municipalities.iterrows():
        code = row["municipality_code"]
        name = str(row["municipality_name"])
        county_code = row["county_code"]
        county_name = str(row["county_name"])

        municipality_features.append({
            "id": f"kommune-{code}",
            "code": code,
            "name": name,
            "county_code": county_code,
            "county_name": county_name,
            "path": polygon_to_svg_path(row.geometry, transform)
        })

    counties_data = {
        **metadata,
        "counties": county_features
    }

    municipalities_data = {
        **metadata,
        "municipalities": municipality_features
    }

    Path(COUNTIES_OUTPUT_FILE).write_text(
        json.dumps(counties_data, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )

    Path(MUNICIPALITIES_OUTPUT_FILE).write_text(
        json.dumps(municipalities_data, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )

    print("--------------------------------")
    print("JSON files generated:")
    print("Counties:", COUNTIES_OUTPUT_FILE, f"({len(county_features)})")
    print(
        "Municipalities:",
        MUNICIPALITIES_OUTPUT_FILE,
        f"({len(municipality_features)})"
    )
    print("--------------------------------")


# --------------------------------------------------
# Main
# --------------------------------------------------

def main():
    layers = get_layers()

    municipalities = download_layer(layers["municipalities"])
    counties = download_layer(layers["counties"])

    municipalities, counties = prepare_data(
        municipalities,
        counties
    )

    export_json(municipalities, counties)


if __name__ == "__main__":
    main()
