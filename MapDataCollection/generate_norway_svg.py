
import requests
import geopandas as gpd

from io import BytesIO
from xml.etree import ElementTree as ET
from pathlib import Path
from shapely.geometry import Polygon, MultiPolygon


# --------------------------------------------------
# Configuration
# --------------------------------------------------

WFS_URL = (
    "https://wfs.geonorge.no/skwms1/"
    "wfs.administrative_enheter"
)

OUTPUT_FILE = "norway_boundaries.svg"

SVG_WIDTH = 1200
SVG_HEIGHT = 1400
PADDING = 30

# Projected coordinate system, suitable for Norway.
TARGET_CRS = "EPSG:25833"


# --------------------------------------------------
# 1. Find the municipality layer
# --------------------------------------------------

def find_municipality_layer():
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

    # Ignore XML namespaces when finding feature types.
    feature_types = [
        element
        for element in root.iter()
        if element.tag.endswith("FeatureType")
    ]

    for feature in feature_types:
        name = next(
            (
                child.text
                for child in feature
                if child.tag.endswith("Name")
            ),
            ""
        )

        title = next(
            (
                child.text
                for child in feature
                if child.tag.endswith("Title")
            ),
            ""
        )

        description = f"{name} {title}".lower()

        if "kommune" in description:
            print(f"Found municipality layer: {name}")
            return name

    raise RuntimeError(
        "Could not find the municipality layer. "
        "Inspect the WFS GetCapabilities response."
    )


# --------------------------------------------------
# 2. Download municipality boundaries
# --------------------------------------------------

def download_municipalities(layer_name):
    print("Downloading municipality boundaries...")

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

    if response.content.lstrip().startswith(b"<"):
        # WFS normally returns GML/XML.
        gdf = gpd.read_file(
            BytesIO(response.content)
        )
    else:
        raise RuntimeError(
            "Unexpected response from WFS."
        )

    if gdf.empty:
        raise RuntimeError(
            "No municipality features were downloaded."
        )

    if gdf.crs is None:
        raise RuntimeError(
            "Downloaded data has no coordinate reference system."
        )

    gdf = gdf.to_crs(TARGET_CRS)

    print(f"Downloaded {len(gdf)} features.")

    return gdf


# --------------------------------------------------
# 3. Find the municipality code column
# --------------------------------------------------

def find_code_column(gdf):
    candidates = [
        "kommunenummer",
        "kommunenr",
        "kommunekode",
        "komnr",
        "kommunenummeret"
    ]

    normalized_columns = {
        "".join(c.lower() for c in col if c.isalnum()): col
        for col in gdf.columns
    }

    for candidate in candidates:
        if candidate in normalized_columns:
            return normalized_columns[candidate]

    # Fallback: look for a column containing
    # four-digit municipality codes.
    for column in gdf.columns:
        values = gdf[column].dropna().astype(str)

        if (
            len(values) > 0
            and values.str.fullmatch(r"\d{4}").mean() > 0.8
        ):
            return column

    raise RuntimeError(
        "Could not identify the municipality code column. "
        f"Available columns: {list(gdf.columns)}"
    )


# --------------------------------------------------
# 4. Convert geographic polygons to SVG paths
# --------------------------------------------------

def polygon_to_svg(geometry, transform):
    if geometry is None or geometry.is_empty:
        return ""

    polygons = []

    if isinstance(geometry, Polygon):
        polygons = [geometry]

    elif isinstance(geometry, MultiPolygon):
        polygons = list(geometry.geoms)

    else:
        if hasattr(geometry, "geoms"):
            for part in geometry.geoms:
                if isinstance(part, Polygon):
                    polygons.append(part)
                elif isinstance(part, MultiPolygon):
                    polygons.extend(part.geoms)

    paths = []

    for polygon in polygons:
        # Include exterior and interior rings.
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
# 5. Generate SVG
# --------------------------------------------------

def generate_svg(gdf):
    print("Preparing SVG...")

    code_column = find_code_column(gdf)

    # Standardize municipality codes.
    gdf["municipality_code"] = (
        gdf[code_column]
        .astype(str)
        .str.replace(r"\.0$", "", regex=True)
        .str.zfill(4)
    )

    # County codes are the first two digits
    # of municipality codes.
    gdf["county_code"] = (
        gdf["municipality_code"].str[:2]
    )

    # Merge municipalities into county polygons.
    counties = gdf.dissolve(
        by="county_code",
        as_index=False
    )

    # Calculate bounds from all geometries.
    min_x, min_y, max_x, max_y = gdf.total_bounds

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

    offset_x = (
        SVG_WIDTH - rendered_width
    ) / 2

    offset_y = (
        SVG_HEIGHT - rendered_height
    ) / 2

    def transform(x, y):
        svg_x = offset_x + (x - min_x) * scale

        # SVG's Y-axis points downwards.
        svg_y = (
            SVG_HEIGHT
            - offset_y
            - (y - min_y) * scale
        )

        return svg_x, svg_y

    svg_parts = []

    svg_parts.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'viewBox="0 0 {SVG_WIDTH} {SVG_HEIGHT}">'
    )

    svg_parts.append("""
    <style>
        .municipality {
            fill: #e8edf2;
            stroke: #ffffff;
            stroke-width: 0.8;
            stroke-linejoin: round;
        }

        .county {
            fill: none;
            stroke: #303840;
            stroke-width: 2.0;
            stroke-linejoin: round;
            pointer-events: none;
        }

        .municipality:hover {
            fill: #8ab4e8;
            cursor: pointer;
        }
    </style>
    """)

    # ----------------------------------------------
    # Municipality paths
    # ----------------------------------------------

    svg_parts.append('<g id="municipalities">')

    for _, row in gdf.iterrows():
        code = row["municipality_code"]

        name = str(
            row.get("kommunenavn", code)
        )

        path = polygon_to_svg(
            row.geometry,
            transform
        )

        svg_parts.append(
            f'<path '
            f'id="kommune-{code}" '
            f'class="municipality" '
            f'data-code="{code}" '
            f'data-name="{name}" '
            f'd=" {path} " '
            f'fill-rule="evenodd" '
            f'title="{name} ({code})" '
            f'/>'
        )

    svg_parts.append('</g>')

    # ----------------------------------------------
    # County paths
    # ----------------------------------------------

    svg_parts.append('<g id="counties">')

    for _, row in counties.iterrows():
        code = str(row["county_code"])

        path = polygon_to_svg(
            row.geometry,
            transform
        )

        svg_parts.append(
            f'<path '
            f'id="fylke-{code}" '
            f'class="county" '
            f'data-code="{code}" '
            f'd=" {path} " '
            f'fill-rule="evenodd" '
            f'title="County {code}" '
            f'/>'
        )

    svg_parts.append('</g>')
    svg_parts.append('</svg>')

    Path(OUTPUT_FILE).write_text(
        "\n".join(svg_parts),
        encoding="utf-8"
    )

    print(f"SVG generated: {OUTPUT_FILE}")
    print(f"Municipalities: {len(gdf)}")
    print(f"Counties: {len(counties)}")


# --------------------------------------------------
# Main
# --------------------------------------------------

def main():
    layer = find_municipality_layer()

    municipalities = download_municipalities(
        layer
    )

    generate_svg(municipalities)


if __name__ == "__main__":
    main()
