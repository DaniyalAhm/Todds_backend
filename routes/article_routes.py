from flask import Flask
from flask_cors import CORS 
import os
import requests
from flask import Blueprint, request, jsonify, session
import json
from format import *
from db import * 
from sqlalchemy import create_engine
from werkzeug.security import generate_password_hash, check_password_hash
from services.article_service import *
from services.users_service import *
from services.freshrss_service import *


article_bp = Blueprint("article", __name__, url_prefix="/api")
@article_bp.route("/ingest/", methods=["POST"])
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

@article_bp.route("/fetch/", methods=["GET"])
def get_articles():

    articles= get_articles_from_db()
    #articles = [x for x in articles if (x['content_status'] != 'summary_only' and x['content_status'] != "failed")]
    return jsonify(articles),200
