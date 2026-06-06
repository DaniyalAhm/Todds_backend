import json
from sqlalchemy import text
from werkzeug.security import generate_password_hash
from db import engine

def retrieve_user(username):
    with engine.begin() as conn:
        result = conn.execute(
            text("""
                SELECT *
                FROM users
                WHERE username = :username
                LIMIT 1;
            """),
            {
                "username": username,
            }
        )

        user = result.mappings().first()

    return dict(user)

def get_privilaged():
    with engine.begin() as conn:
        result = conn.execute(text("""
            SELECT *
            FROM users
            WHERE privilege=0;
        """))

        articles = [dict(row._mapping) for row in result]

    return jsonify(articles)

def create_user(user):
    username = user.get("username")
    password = user.get("password")



    name = user.get("name")
    email = user.get("email")
    preferences = user.get("preferences", {})

    password_hash = generate_password_hash(password)

    if not username or not password or not email:
        raise ValueError("username, password, and email are required")
    with engine.begin() as conn:
        result = conn.execute(text("""
            INSERT INTO users (
                username,
                password_hash,
                name,
                email,
                preferences
            )
            VALUES (
                :username,
                :password_hash,
                :name,
                :email,
                CAST(:preferences AS jsonb)
            )
            RETURNING id, username, name, email, preferences, created_at;
        """), {
            "username": username,
            "password_hash": password_hash,
            "name": name,
            "email": email,
            "preferences": json.dumps(preferences)
        })

        return dict(result.fetchone()._mapping)
