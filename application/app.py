import os
from flask import Flask
from dotenv import load_dotenv

load_dotenv()
SECRET_KEY = os.getenv("APP_SECRET_KEY")

app = Flask(__name__)
app.secret_key = SECRET_KEY