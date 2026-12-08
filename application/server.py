import os
import requests
import json
import random
import mysql.connector

from datetime import date, datetime
from zoneinfo import ZoneInfo
from pathlib import Path, PurePath
from io import BytesIO
from flask import Flask, g, render_template, abort, send_file
from dotenv import load_dotenv
from PIL import Image, ImageDraw, ImageFont
from typing import cast

load_dotenv()

API_KEY = os.getenv("GOOGLE_MAPS_API_KEY")
DEBUG_MODE = os.getenv("DEBUG")
SECRET_KEY = os.getenv("APP_SECRET_KEY")
DATABASE_USER = os.getenv("DATABASE_USER")
DATABASE_PSW = os.getenv("DATABASE_PSW")


app = Flask(__name__)
app.secret_key = SECRET_KEY



# region database-conn

def get_db():
    if not hasattr(g, "_database"):
        g._database = mysql.connector.connect(
            user=DATABASE_USER, password=DATABASE_PSW, host='127.0.0.1', database='norwaydle_db')
    return g._database

@app.teardown_appcontext
def teardown_db(error):
    db = getattr(g, '_database', None)
    if db is not None:
        db.close()

# endregion


@app.route("/")
def index():
    return render_template('index.html')


@app.route("/dailyImg/<int:i>", methods=["GET"])
def dailyImgs(i):
    if i < 0 or i > 3:
        abort(404)

    path = getDailyImage(i)

    if isinstance(path, PurePath) and path.is_file():
        return send_file(path_or_file = path, mimetype = "image/jpeg")
    else:
        return abort(500, description="The server failed to find or generate the daily images.")




#region dailyImageGen

def getDailyImage(i):
    if i < 0 or i > 3:
        return -1

    currDate = datetime.now(ZoneInfo("Europe/Stockholm")).date()
    fileName = str(currDate) + "_" + str(i) + ".jpg"
    path = Path(app.root_path) / "dailyImages" / fileName

    if path.is_file():
        return path

    deleteDailyImages()
    name = generateDailyMunicipality(currDate) 
    if name == -1:
        return -1

    #TODO
    generateDailyImages(currDate, name)

    if path.is_file():
        return path
    else:
        return -1
        
def deleteDailyImages():
    print("Deleting old daily images")
    path = Path(app.root_path) / "dailyImages"

    for item in path.iterdir():
        if item.is_file():
            item.unlink()

#TODO fix this shit
def generateDailyImages(currDate, name):
    print("Attempting to generate daily images")

    width, height = 600, 400
    text_color = (255, 255, 255)  # White
    position = (width / 2, height / 2)

    for i in range(0, 4):

        r = random.randint(-50, 50)
        g = random.randint(-50, 50)
        b = random.randint(-50, 50)

        image = Image.new("RGB", (width, height), color=(100+r, 100+g, 100+b))  # Dark slate blue
        draw = ImageDraw.Draw(image)

        font = ImageFont.load_default(size=48)
        text = name

        draw.text(position, text, fill=text_color, font=font)
        path = Path(app.root_path) / "dailyImages" / f"{currDate}_{i}.jpg"
        image.save(path)

    print("Finished generating daily images")
    return


#endregion


#region dailyMunicipality

def getDailyMunicipality(currDate):
    if type(currDate) != date:
        return -1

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

        if result is None:
            daily = generateDailyMunicipality(currDate)
            if daily == -1:
                return -1
            municipality = daily
        else:
            municipality = result[0]
    
        return municipality

    except mysql.connector.Error as er:
        print(er)
        if cur:
            db.rollback()
            cur.close()
        return -1

def generateDailyMunicipality(curr_date):
    if type(curr_date) != date:
            print("Error: Date is not a valid date")
            return -1
    
    municipalities = getAllMunicipalities()
    if municipalities == -1:
        print("Error: Could not get all Municipalities")
        return -1

    dailyNum = random.randint(0, len(municipalities))
    daily = municipalities[dailyNum]
    name = daily.get("name")

    try:
        db = get_db()
        cur = db.cursor()
        sql = """
            INSERT IGNORE INTO daily_municipalities (daily_date, municipality)
                VALUES (%s, %s)
            """
        cur.execute(sql, (curr_date, name))
        db.commit()
        if cur.rowcount == 1:
            print(f"Daily municipality choosen as {name} and was added to the database")
        else:
            name = getDailyMunicipality(curr_date)
        cur.close()
        return name

    except mysql.connector.Error as er:
        print(er)
        if cur:
            db.rollback()
            cur.close()
            print("Error: Something went wrong when accessing the database")
        return -1


#endregion


def getAllMunicipalities():
    path = Path(app.root_path) / "static" / "kommuner.json"
    if not isinstance(path, PurePath) or not path.is_file():
        return -1

    with open(path, "r", encoding="utf-8") as file:
        data = json.load(file)

    municipalities = data.get("municipalities")
    if municipalities == None:
        return -1
    return municipalities






if __name__ == "__main__":
    app.run(debug=bool(DEBUG_MODE))
