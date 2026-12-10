import os
import requests
import json
import random
import mysql.connector

from datetime import date, datetime
from zoneinfo import ZoneInfo
from pathlib import Path, PurePath
from io import BytesIO
from flask import Flask, g, render_template, abort, send_file, jsonify
from dotenv import load_dotenv
from PIL import Image, ImageDraw, ImageFont
from typing import cast
from app import app
from database import get_db
from streetView import getRandomCoordinatesIn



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
    name = daily.get("name")

    # get 4 daily image coordinates for this municipality
    coordinates, err = getRandomCoordinatesIn(daily, 4)
    if err != 0:
        return {}, err


    # add to the database
    success, err = addMunicipalityForDateToDb(daily, currDate, coordinates)
    if err != 0:
        return {}, err

    # municipality for currDate was already present in the db
    if success == False:
        municipality, err = getDailyMunicipality()
        return municipality, err


    #TODO - generate street view images
    return daily, 0

def addMunicipalityForDateToDb(municipality, currDate, coordinates):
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