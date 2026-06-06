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
app = Flask(__name__)
# Initialize CORS for the entire app
# This allows requests from ANY origin (* means all origins)

app.secret_key = os.getenv("SECRET_KEY", "dev-secret-key-change-later")
FRESHRSS_BASE_URL = "http://freshrss/api/greader.php"
CORS(app)

init_db()

#TODO HIde these for security purposes
FRESHRSS_API_URL = f"{FRESHRSS_BASE_URL}/reader/api/0/stream/contents/reading-list"

DATABASE_URL = os.getenv("DATABASE_URL")

engine = create_engine(DATABASE_URL)
FRESHRSS_USER = "himynameistodd"
FRESHRSS_PASSWORD ="#3H5Ddy473"
@app.route("/api/ingest", methods=["POST"])
def ingest_articles():


    items = make_api_request()
    saved_count = 0

    for item in items:
        article = normalize_article(item)
        save_article(article)
        saved_count += 1

    return jsonify({
        "message": "Articles ingested",
        "saved_count": saved_count
    }), 201

@app.route("/api/login", methods=["POST"])
def login():
    data = request.get_json()

    username = data.get("username")
    password = data.get("password")

    print("Incoming user:", data)
    if not username or not password:
        return jsonify({"error": "Username and password are required"}), 400

    user = retrieve_user(username)

    if not user:
        return jsonify({"error": "User not found"}), 404

    if not check_password_hash(user["password_hash"], password):
        return jsonify({"error": "Incorrect password"}), 401

    session["user_id"] = user["id"]

    return jsonify({
        "message": "Signed in successfully",
        "user": {
            "id": user["id"],
            "username": user["username"],
            "name": user["name"],
            "email": user["email"],
            "preferences": user["preferences"],
        }
    }), 200

@app.route("/api/users", methods=["POST"])
def create_user_route():
    user = request.get_json()

    print("Incoming user:", user)
    if not user:
        return jsonify({"error": "Missing JSON body"}), 400

    required_fields = ["username", "password", "email"]

    for field in required_fields:
        if not user.get(field):

            return jsonify({"error": f"Missing required field: {field}"}), 400

    try:
        new_user = create_user(user)

        return jsonify({
            "message": "User created successfully",
            "user": new_user
        }), 201

    except Exception as e:
        return jsonify({
            "error": "Could not create user",
            "details": str(e)
        }), 400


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


@app.route("/api_fetch")
def get_articles():

    articles= get_articles_from_db()
    #articles = [x for x in articles if (x['content_status'] != 'summary_only' and x['content_status'] != "failed")]
    return jsonify(articles),200



if __name__ == '__main__':

    app.run(debug=True, host="0.0.0.0", port=5000)
