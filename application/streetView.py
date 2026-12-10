import os
import requests
import random

from flask import abort
from dotenv import load_dotenv
from shapely.geometry import Point, Polygon
from pyproj import Transformer


load_dotenv()
API_KEY = os.getenv("GOOGLE_MAPS_API_KEY")


def getRandomCoordinatesIn(region, numOfPoints, maxRequests=30):
    if numOfPoints < 0:
        return [], [500, "An error occured when getting the image-coordinates"]
    
    polygons = [
        Polygon(rings[0], rings[1:])
        for rings in region["coordinates"]
    ]
    polygons = [p for p in polygons if not p.is_empty]

    coordinates = []
    req = 0
    transformer = Transformer.from_crs("EPSG:3035", "EPSG:4326", always_xy=True)
    while len(coordinates) < numOfPoints:
        if req == maxRequests:
            print(f"Error: Could not find enough spots with street view imagery for {region['name']}")
            return [], [500, "An error occured when getting the image-coordinates"]
        
        x, y = getPointInPolygons(polygons)
        lon, lat = transformer.transform(x, y)

        hasImage, err = checkIfCoordinateHasImage(lat, lon)
        if err != 0:
            return [], err

        if not hasImage:
            req+=1
            continue
        
        coordinates.append([lat, lon])
        req = 0

    return coordinates, 0

def getPointInPolygons(polygons, min_area=3_000_000, maxAttempts=1000):
    # Drop small islands, but never end up with nothing to choose from.
    large = [p for p in polygons if p.area >= min_area]
    if not large:
        large = [max(polygons, key=lambda p: p.area)]

    # Choose a polygon proportionally to its area
    polygon = random.choices(large, weights=[p.area for p in large])[0]
    min_x, min_y, max_x, max_y = polygon.bounds
    for _ in range(maxAttempts):
        x = random.uniform(min_x, max_x)
        y = random.uniform(min_y, max_y)

        if polygon.contains(Point(x, y)):
            return x, y

    # Extremely unlikely; guaranteed to be inside the polygon.
    point = polygon.representative_point()
    return point.x, point.y

def checkIfCoordinateHasImage(lon, lat):
    url = "https://maps.googleapis.com/maps/api/streetview/metadata"
    params = getStreetViewParams(lon, lat)
    print(f"Sending a street view request for metadata for location '{lon} {lat}'.")

    try:
        response = requests.get(url, params=params, timeout=20)
        if response.status_code != 200:
            return False, [502, response.status_code]

        data = response.json()
        if data["status"] == "OK":
            print(f"Location '{lon} {lat}' has a valid street view image\n")
            return True, 0
        elif data["status"] == "ZERO_RESULTS":
            print(f"Location '{lon} {lat}' does not have a valid street view image\n")
            return False, 0
        else:
            err = data["error_message"] if data["error_message"] != None else ""
            print(f"Something went wrong when requesting street view data. Status: {data['status']}, {err} \n")
            return False, [502, "An error occured when getting the image-coordinates"]
    except requests.RequestException as e:
        return False, [502, e]

def getStreetViewParams(lat, lon):
    params = {
        "location": f"{lat},{lon}",
        "size": "600x400",
        "heading": 0,
        "pitch": 0,
        "radius": 1500,
        "fov": 120,
        "return_error_code": "true",
        "key": API_KEY
    }

    return params