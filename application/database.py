import os
import mysql.connector
from flask import g
from dotenv import load_dotenv

load_dotenv()

DATABASE_USER = os.getenv("DATABASE_USER")
DATABASE_PSW = os.getenv("DATABASE_PSW")


def get_db():
    if not hasattr(g, "_database"):
        g._database = mysql.connector.connect(
            user=DATABASE_USER, password=DATABASE_PSW, host='127.0.0.1', database='norwaydle_db')
    return g._database