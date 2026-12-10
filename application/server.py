import os
import requests
import json
import random

from datetime import date, datetime
from zoneinfo import ZoneInfo
from pathlib import Path, PurePath
from io import BytesIO
from flask import Flask, g, render_template, abort, send_file, jsonify
from dotenv import load_dotenv
from PIL import Image, ImageDraw, ImageFont
from typing import cast
from regionInteractions import getDailyMunicipality
from database import get_db
from app import app

load_dotenv()

API_KEY = os.getenv("GOOGLE_MAPS_API_KEY")
DEBUG_MODE = os.getenv("DEBUG")



@app.teardown_appcontext
def teardown_db(error):
    db = getattr(g, '_database', None)
    if db is not None:
        db.close()


@app.route("/")
def index():
    return render_template('index.html')


@app.route("/daily")
def daily():
    daily, err = getDailyMunicipality()
    if err != 0:
        return abort(err[0], description=err[1])

    return daily.get("name")



# @app.route("/dailyImg/<int:i>", methods=["GET"])
# def dailyImgs(i):
#     if i < 0 or i > 0:
#         abort(404)

#     path = getDailyImage(i)

#     if isinstance(path, PurePath) and path.is_file():
#         return send_file(path_or_file = path, mimetype = "image/jpeg")
#     else:
#         return abort(500, description="The server failed to find or generate the daily images.")




#region dailyImageGen

#TODO fix this shit

def getDailyImage(i):
    if i < 0 or i > 3:
        return -1

    currDate = datetime.now(ZoneInfo("Europe/Stockholm")).date()
    fileName = str(currDate) + "_" + str(i) + ".jpg"
    path = Path(app.root_path) / "dailyImages" / fileName

    if path.is_file():
        return path

    
    deleteDailyImages()
    #TODO
    name = generateDailyMunicipality(currDate) 
    if name == -1:
        return -1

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

def generateDailyImages(currDate, name):
    print("Attempting to generate daily images")

    width, height = 600, 400
    text_color = (255, 255, 255)  # White
    position = (width / 2, height / 2)

    for i in range(0, 1):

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





if __name__ == "__main__":
    app.run(debug=bool(DEBUG_MODE))
