from flask import Flask
from flask_cors import CORS
import os
import requests
import json
from format import *
app = Flask(__name__)
# Initialize CORS for the entire app
# This allows requests from ANY origin (* means all origins)
CORS(app, resources={r"/api/*": {"origins": "*"}})


#TODO HIde these for security purposes
FRESHRSS_BASE_URL = "http://172.26.0.1:8080/api/greader.php"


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
