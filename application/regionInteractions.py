import json
import random
import mysql.connector

from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path, PurePath
from typing import cast, Any
from app import app
from database import get_db
from streetView import getRandomCoordinatesIn, generateStreetViewImageAt



def getAllMunicipalities():
    path = Path(app.root_path) / "static" / "kommuner.json"
    if not isinstance(path, PurePath) or not path.is_file():
        return {}, [500, "An error occured when getting municipality json data"]

    with open(path, "r", encoding="utf-8") as file:
        data = json.load(file)

    municipalities = data.get("municipalities")
    if municipalities == None:
        return {}, [500, "An error occured when getting municipality json data"]
    return municipalities, 0

def getAllCounties():
    path = Path(app.root_path) / "static" / "fylker.json"
    if not isinstance(path, PurePath) or not path.is_file():
        return {}, [500, "An error occured when getting county json data"]

    with open(path, "r", encoding="utf-8") as file:
        data = json.load(file)

    counties = data.get("counties")
    if counties == None:
        return {}, [500, "An error occured when getting county json data"]
    return counties, 0


def getDailyMunicipality():
    currDate = datetime.now(ZoneInfo("Europe/Stockholm")).date()

    try:
        db = get_db()
        cur = db.cursor()
        sql = """
            SELECT d.municipality
            FROM daily_municipalities d
            WHERE d.daily_date = %s
            """
        cur.execute(sql, (currDate,))
        result = cast(tuple[str] | None, cur.fetchone())
        cur.close()

    except mysql.connector.Error as er:
        print(f"Error: {er}")
        if db:
            db.rollback()
        if cur:
            cur.close()
        return {}, [500, "An error occured when trying to connect to the database"]


    # generate a municipality for the date and return it
    if result is None:
        municipality, err = generateDailyMunicipality()
        if err != 0:
            return {}, err
        else:
            return municipality, 0

    # get the municipality object for the current date 
    else:
        name = result[0]
        municipalities, err = getAllMunicipalities()
        if err != 0:
            return {}, err

        municipality = next((m for m in municipalities if m.get("name") == name), None)
        if municipality == None:
            return {}, [500, "An error occured when getting municipality"]

        return municipality, 0

def generateDailyMunicipality():
    currDate = datetime.now(ZoneInfo("Europe/Stockholm")).date()

    municipalities, err = getAllMunicipalities()
    if err != 0:
        return {}, err

    # generate a daily municipality
    dailyNum = random.randint(0, len(municipalities))
    daily = municipalities[dailyNum]

    # get 4 daily image coordinates for this municipality
    coordinates, err = getRandomCoordinatesIn(daily, 4)
    if err != 0:
        return {}, err


    # add to the database
    success, err = addMunicipalityToDb(daily, currDate, coordinates)
    if err != 0:
        return {}, err

    # municipality for currDate was already present in the db
    if success == False:
        municipality, err = getDailyMunicipality()
        return municipality, err


    # generate street view images
    err = generateDailyImages(coordinates)
    if err != 0:
        return {}, err

    return daily, 0

def addMunicipalityToDb(municipality, currDate, coordinates):
    name = municipality.get("name")
    try:
        db = get_db()
        cur = db.cursor()
        
        # add daily municipality
        sql = """
            INSERT IGNORE INTO daily_municipalities (daily_date, municipality)
                VALUES (%s, %s)
            """
        cur.execute(sql, (currDate, name))

        # it already exists a municipality for this date
        if cur.rowcount == 0:
            print(f"Error: Tried to add {name} to db for date {currDate}, but that date already has a municipality")
            return False, 0
        elif cur.rowcount == -1:
            db.rollback()
            cur.close()
            print(f"Error: Could not determine if date {currDate} was in the db or not.")
            return False, [500, "An error occured when trying to connect to the database"]


        # add coordinates
        sql = """
            INSERT INTO daily_coordinates (daily_date, coordinate)
            VALUES (%s, ST_GeomFromText(%s, 4326))
            """
        
        dbCoordinates = [
            (currDate, f"POINT({coordinates[0][1]} {coordinates[0][0]})"),
            (currDate, f"POINT({coordinates[1][1]} {coordinates[1][0]})"),
            (currDate, f"POINT({coordinates[2][1]} {coordinates[2][0]})"),
            (currDate, f"POINT({coordinates[3][1]} {coordinates[3][0]})")
        ]
        
        cur.executemany(sql, dbCoordinates)
        db.commit()
        cur.close()
        print(f"Daily municipality choosen as {name}. Db was updated with municipality and 4 coordinates for date {currDate}")
        return True, 0

    except mysql.connector.Error as e:
            print(f"Error: {e}")
            if db:
                db.rollback()
            if cur:
                cur.close()
            return False, [500, "An error occured when trying to connect to the database"]


def getDailyImage(num):
    if num < 0 or num > 3:
        return {}, [404, "Not found"]

    currDate = datetime.now(ZoneInfo("Europe/Stockholm")).date()
    path = Path(app.root_path) / "dailyImages" / f"{currDate}_{num}.jpeg"

    # check if images already exists
    if path.is_file():
        return path, 0

    try:
        # Check db for daily municipality and get coordinates
        db = get_db()
        cur = db.cursor()
        sql = """
            SELECT dm.daily_date, dm.municipality, dc.id, ST_X(dc.coordinate) AS longitude, ST_Y(dc.coordinate) AS latitude
            FROM daily_municipalities dm
            LEFT JOIN daily_coordinates dc ON dc.daily_date = dm.daily_date
            WHERE dm.daily_date = %s;
            """
        cur.execute(sql, (currDate,))
        results = cast(list[tuple[Any, ...]], cur.fetchall())
        cur.close()

    except mysql.connector.Error as e:
        print(f"Error: {e}")
        if db:
            db.rollback()
        if cur:
            cur.close()
        return False, [500, "An error occured when trying to connect to the database"]


    # gets coordinates in lat - lon
    coordinates = [ (row[4], row[3]) for row in results if row[2] is not None]

    # at least 4 coordinates exists in the db
    if len(coordinates) >= 4:
        coordinates = coordinates[0:4]
        err = generateDailyImages(coordinates)
        if err != 0:
            return {}, err

    # db does not contain date and coordinates -> generateDailyMunicipality
    else:
        _, err = generateDailyMunicipality()
        if err != 0:
            return {}, err


    # now return the correct image since it shoud be generated by either generateDailyImages or generateDailyMunicipality
    if path.is_file():
            return path, 0
    else:
        print(f"Error: Should have generated daily images, but they were not found")
        return {}, [500, "Failed to generate a municipality"]

def generateDailyImages(coordinates):
    deleteDailyImages()
    print("Starting to generate daily street view images.")

    i = 0
    for coordinate in coordinates:
        lat = coordinate[0]
        lon = coordinate[1]
        err = generateStreetViewImageAt(lat, lon, i)
        if err != 0:
            return err
        i+=1

    print("Successfully generated all street view images.\n")
    return 0

def deleteDailyImages():
    print("Deleting old daily images")
    path = Path(app.root_path) / "dailyImages"

    for item in path.iterdir():
        if item.is_file():
            item.unlink()

    