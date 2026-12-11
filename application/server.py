import os

from pathlib import Path, PurePath
from flask import Flask, g, render_template, abort, send_file
from dotenv import load_dotenv
from regionInteractions import getDailyMunicipality, getDailyImage
from app import app
from threading import Lock


load_dotenv()
dailyMunicipalityLock = Lock()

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
    with dailyMunicipalityLock:
        daily, err = getDailyMunicipality()
        if err != 0:
            abort(err[0], description=err[1])
            return # this wont get called, but pylance complains if it is not there

        return daily.get("name")


@app.route("/daily/<int:i>", methods=["GET"])
def dailyImage(i):
    if i < 0 or i > 3:
        abort(404)

    with dailyMunicipalityLock:
        path, err = getDailyImage(i)
        if err != 0:
            abort(err[0], description=err[1])

        if isinstance(path, PurePath) and path.is_file():
            return send_file(path_or_file = path, mimetype = "image/jpeg")
        else:
            abort(500, description="The server failed to find or generate the daily images.")






if __name__ == "__main__":
    app.run(debug=bool(DEBUG_MODE))
