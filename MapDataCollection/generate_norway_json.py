import json
import requests
import geopandas as gpd
import xml.etree.ElementTree as ET

from io import BytesIO
from pathlib import Path
from shapely.affinity import affine_transform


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

# Decimals kept for SVG coordinates and for the raw EPSG:3035 coordinates
# (EPSG:3035 is in meters, so 2 decimals = centimeters).
SVG_DECIMALS = 2
COORDINATE_DECIMALS = 2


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


def clean_name(value):
    """
    Keep only the first part of a multilingual name.

    "Trøndelag - Trööndelage" -> "Trøndelag"

    The separator is a hyphen surrounded by spaces, so names that merely
    contain a hyphen (e.g. "Nord-Aurdal") are left untouched.
    """
    name = str(value)

    if " - " in name:
        name = name.split(" - ", 1)[0]

    return name.strip()


def iter_polygons(geometry):
    """Yield every Polygon in a Polygon / MultiPolygon / collection."""
    if geometry is None or geometry.is_empty:
        return

    if geometry.geom_type == "Polygon":
        yield geometry

    elif hasattr(geometry, "geoms"):
        for part in geometry.geoms:
            yield from iter_polygons(part)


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
        municipalities[municipality_name_col].apply(clean_name)
        if municipality_name_col
        else municipalities["municipality_code"]
    )

    # Standardize county information.
    counties["county_code"] = (
        counties[county_code_col]
        .apply(lambda x: normalize_code(x, 2))
    )

    counties["county_name"] = counties[county_name_col].apply(clean_name)

    # Map county codes to (cleaned) county names.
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
# 4. Geometry -> SVG path / raw coordinates
# --------------------------------------------------

def fit_matrix(bounds):
    """
    Build an affine matrix that scales and centers `bounds` so they fill
    the SVG viewport (minus padding) while keeping the aspect ratio.

    SVG's y-axis points down, so y is flipped.
    Returned in shapely's [a, b, d, e, xoff, yoff] order:
        svg_x =  a * x + xoff
        svg_y =  e * y + yoff
    """
    min_x, min_y, max_x, max_y = bounds

    scale = min(
        (SVG_WIDTH - 2 * PADDING) / (max_x - min_x),
        (SVG_HEIGHT - 2 * PADDING) / (max_y - min_y)
    )

    offset_x = (SVG_WIDTH - (max_x - min_x) * scale) / 2
    offset_y = (SVG_HEIGHT - (max_y - min_y) * scale) / 2

    return [
        scale, 0,
        0, -scale,
        offset_x - min_x * scale,
        SVG_HEIGHT - offset_y + min_y * scale
    ]


def to_svg_path(geometry, matrix):
    """Convert a (Multi)Polygon into an SVG path string using `matrix`."""
    parts = []

    for polygon in iter_polygons(affine_transform(geometry, matrix)):
        for ring in (polygon.exterior, *polygon.interiors):
            points = [
                f"{x:.{SVG_DECIMALS}f} {y:.{SVG_DECIMALS}f}"
                for x, y in ring.coords
            ]
            parts.append("M " + " L ".join(points) + " Z")

    return " ".join(parts)


def to_coordinates(geometry):
    """
    Return the original EPSG:3035 coordinates as nested lists:
    [polygon][ring][point] = [x, y]
    The first ring of each polygon is the exterior, the rest are holes.
    """
    return [
        [
            [
                [round(x, COORDINATE_DECIMALS), round(y, COORDINATE_DECIMALS)]
                for x, y in ring.coords
            ]
            for ring in (polygon.exterior, *polygon.interiors)
        ]
        for polygon in iter_polygons(geometry)
    ]


# --------------------------------------------------
# 5. Export the two JSON files
# --------------------------------------------------

def export_json(municipalities, counties):
    print("Converting geometries to SVG paths...")

    metadata = {
        "crs": TARGET_CRS,
        "viewBox": f"0 0 {SVG_WIDTH} {SVG_HEIGHT}",
        "width": SVG_WIDTH,
        "height": SVG_HEIGHT
    }

    # All counties share one transform so they fit together.
    county_matrix = fit_matrix(counties.total_bounds)

    county_features = [
        {
            "code": row["county_code"],
            "name": row["county_name"],
            "path": to_svg_path(row.geometry, county_matrix),
            "coordinates": to_coordinates(row.geometry)
        }
        for _, row in counties.iterrows()
    ]

    # Each county's municipalities share one transform that is fitted to
    # that county alone, so they fill the whole viewport.
    municipality_features = []

    for county_code, group in municipalities.groupby("county_code"):
        matrix = fit_matrix(group.total_bounds)

        for _, row in group.iterrows():
            municipality_features.append({
                "code": row["municipality_code"],
                "name": row["municipality_name"],
                "county_code": county_code,
                "county_name": row["county_name"],
                "path": to_svg_path(row.geometry, matrix),
                "coordinates": to_coordinates(row.geometry)
            })

    Path(COUNTIES_OUTPUT_FILE).write_text(
        json.dumps(
            {**metadata, "counties": county_features},
            ensure_ascii=False,
            indent=2
        ),
        encoding="utf-8"
    )

    Path(MUNICIPALITIES_OUTPUT_FILE).write_text(
        json.dumps(
            {**metadata, "municipalities": municipality_features},
            ensure_ascii=False,
            indent=2
        ),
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