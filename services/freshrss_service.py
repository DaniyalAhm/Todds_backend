
from flask import Flask
from flask_cors import CORS 
import os
import requests
from flask import Flask, request, jsonify, session
import json
from format import *
from db import * 
from sqlalchemy import create_engine
from werkzeug.security import generate_password_hash, check_password_hash
from services.article_service import *
from services.users_service import *

FRESHRSS_BASE_URL = "http://freshrss/api/greader.php"
FRESHRSS_API_URL = f"{FRESHRSS_BASE_URL}/reader/api/0/stream/contents/reading-list"
FRESHRSS_USER = "himynameistodd"
FRESHRSS_PASSWORD ="#3H5Ddy473"

def get_freshrss_token():
    url = f"{FRESHRSS_BASE_URL}/accounts/ClientLogin"

    response = requests.post(
        url,
        data={
            "Email": FRESHRSS_USER,
            "Passwd": FRESHRSS_PASSWORD,
        },
        timeout=10,
    )

    response.raise_for_status()

    for line in response.text.splitlines():
        if line.startswith("Auth="):
            return line.split("=", 1)[1]

    raise RuntimeError(f"No Auth token found. Response was: {response.text}")

def make_api_request( method="GET", max_pages=100):

    token = get_freshrss_token()
    all_items = []
    bookmark = None
    headers = {
        "Authorization": f"GoogleLogin auth={token}"
    }
    for i in range(max_pages):
        params = {
                "n":100
            }

        if bookmark:
            params['c']=bookmark
    
        response = requests.get(

            url=FRESHRSS_API_URL,
            headers=headers,
            params=params,
            timeout=15
        )

        response.raise_for_status()

        data = response.json()
        items = data.get("items", [])
        all_items.extend(items)
        bookmark = data.get('continuation')
        if not bookmark:
            break

    if len(all_items)>0:
        print(f"API REQUEST SUCCESSFUL, RETRIEVED {len(all_items)} ARTICLES")
    else:
        print("WARNING API REQUEST UNSUCESSFUL")

    return all_items




