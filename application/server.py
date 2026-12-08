import os
import requests
import json
import random

from datetime import date, datetime
from zoneinfo import ZoneInfo
from pathlib import Path, PurePath
from io import BytesIO
from flask import *
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__)

API_KEY = os.getenv("GOOGLE_MAPS_API_KEY")
DEBUG_MODE = os.getenv("DEBUG")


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
    generateDailyImages()

    if path.is_file():
        return path
    else:
        return -1
        

def deleteDailyImages():
    path = Path(app.root_path) / "dailyImages"

    for item in path.iterdir():
        if item.is_file():
            item.unlink()


def generateDailyImages():
    daily = generateDailyMunicipality()
    print("Attempting to generating daily images")

    params = {
        "location": f"{0},{0}",
        "size": "600x400",
        "heading": 0,
        "pitch": 0,
        "fov": 90,
        "return_error_code": "true",
        "key": API_KEY
    }

    
    return


def generateDailyMunicipality():
    path = Path(app.root_path) / "static" / "kommuner.json"
    if not isinstance(path, PurePath) or not path.is_file():
        return -1

    with open(path, "r", encoding="utf-8") as file:
        data = json.load(file)

    municipalities = data.get("municipalities")
    if municipalities == None:
        return -1

    dailyNum = random.randint(0, len(municipalities))
    daily = municipalities[dailyNum]
    name = daily.get("name")
    print(f"Daily municipality choosen as {name}")
    return daily



#endregion


if __name__ == "__main__":
    app.run(debug=DEBUG_MODE)
