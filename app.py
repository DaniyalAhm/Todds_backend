from flask import Flask
from flask_cors import CORS
import os
import requests
from flask import Flask, request, jsonify
import json
from format import *
from db import * 

from sqlalchemy import create_engine

from services.articles_service import *
from services.users_service import *
app = Flask(__name__)
# Initialize CORS for the entire app
# This allows requests from ANY origin (* means all origins)
CORS(app, resources={r"/api/*": {"origins": "*"}})

init_db()

#TODO HIde these for security purposes
FRESHRSS_BASE_URL = "http://172.26.0.1:8080/api/greader.php"

DATABASE_URL = os.getenv("DATABASE_URL")

engine = create_engine(DATABASE_URL)
FRESHRSS_USER = "himynameistodd"
FRESHRSS_PASSWORD ="#3H5Ddy473"


@app.route("/api/login", methods=["POST"])
def login():
    data = request.get_json()

    username = data.get("username")
    password = data.get("password")

    if not username or not password:
        return jsonify({"error": "Username and password are required"}), 400

    user = users.get(username)

    if not user:
        return jsonify({"error": "User not found"}), 404

    if not check_password_hash(user["password"], password):
        return jsonify({"error": "Incorrect password"}), 401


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

def make_api_request(url, method="GET", headers=None, data=None, json_data=None, params=None):
    try:
        response = requests.request(
            method,
            url,
            headers=headers,
            data=data,
            json=json_data,
            params=params,
            timeout=10
        )

        response.raise_for_status()

        try:
            return response.json()
        except json.JSONDecodeError:
            return {
                "message": f"Warning: Response is not valid JSON. Raw response: {response.text}"
            }

    except requests.exceptions.RequestException as e:
        print(f"Request Error: {e}")
        return {"message": f"Error: {e}"}


@app.route("/api_fetch")
def get_articles():

    token: str= get_freshrss_token()
    headers = {
        "Authorization": f"GoogleLogin auth={token}"
    }

    response = requests.get(FRESHRSS_API_URL, headers=headers)
    response.raise_for_status()

    data = response.json()
    articles = [normalize_article(item) for item in data.get("items", [])]

    return jsonify(articles)


if __name__ == '__main__':
    app.run(debug=True, host="0.0.0.0", port=5000)
