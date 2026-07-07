
from flask import Flask

from flask import Blueprint, request, jsonify, session
import os
import requests
import json
from format import *
from db import * 
from sqlalchemy import create_engine
from werkzeug.security import generate_password_hash, check_password_hash
from services.article_service import *
from services.users_service import *



auth_bp = Blueprint("auth", __name__, url_prefix="/api")
@auth_bp.route("/login", methods=["POST"])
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
    session["username"] = user["username"]

    print("Session after login:", session)

    return jsonify({
        "message": "Signed in successfully",
        "user": {
            "id": user["id"],
            "username": user["username"],
            "name": user["name"],
            "email": user["email"],
            "categories": user["categories"],
        }
    }), 200


@auth_bp.route("/create_user", methods=["POST"])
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

