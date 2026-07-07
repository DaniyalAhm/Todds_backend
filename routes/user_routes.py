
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


user_bp = Blueprint("user", __name__, url_prefix="/api")
@user_bp.route("/add_categories", methods=["POST"])
def add_categories():
    data = request.get_json()
    response = add_category_db(session['user_id'],data.get('category'))
    return jsonify(response), 200

@user_bp.route("/add_feed", methods=["POST"])
def add_feed_to_category():
    data = request.get_json()
    response = add_feed_to_category_db(session['user_id'],data)
    if "error" in response:
        return jsonify(response),400
    return jsonify(response), 200

@user_bp.route("/remove_feed", methods=["POST"])
def remove_feed_to_category():
    data = request.get_json()

    response = remove_feed_from_category_db(session['user_id'],data)
    return jsonify(response), 200


@user_bp.route("/get_user/", methods=["GET"])
def get_user_info():
    print(session)
    response = retrieve_user_by_id(session['user_id'])

    if not response:
        return jsonify({'error':'Authorization required'})

    return jsonify({
        'message': "Info received successfully",
        'data': response
    }
    )


