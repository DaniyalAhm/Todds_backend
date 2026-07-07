import json

from flask import jsonify
from sqlalchemy import text
from werkzeug.security import generate_password_hash
from db import engine


# -------------------------
# Shared helpers
# -------------------------

def require_user(user_id):
    if not user_id:
        return {"error": "Not authenticated"}
    return None


def category_exists_db(conn, user_id, category_id):
    return conn.execute(
        text("""
            SELECT EXISTS (
                SELECT 1
                FROM jsonb_array_elements(categories) AS category
                WHERE category ->> 'id' = :category_id
            )
            FROM users
            WHERE id = :user_id
        """),
        {
            "user_id": user_id,
            "category_id": category_id
        }
    ).scalar()


def feed_exists_db(conn, user_id, category_id, feed_id):
    return conn.execute(
        text("""
            SELECT EXISTS (
                SELECT 1
                FROM jsonb_array_elements(categories) AS category,
                     jsonb_array_elements(
                        COALESCE(category -> 'feeds', '[]'::jsonb)
                     ) AS feed_item
                WHERE category ->> 'id' = :category_id
                AND feed_item ->> 'id' = :feed_id
            )
            FROM users
            WHERE id = :user_id
        """),
        {
            "user_id": user_id,
            "category_id": category_id,
            "feed_id": feed_id
        }
    ).scalar()


def validate_category_data(data):
    category_id = data.get("id")
    category_name = data.get("name")

    if not category_id or not category_name:
        return None, {"error": "Category id and name are required"}

    category = {
        "id": category_id,
        "name": category_name,
        "feeds": []
    }

    return category, None


def validate_feed_data(data):
    category_id = data.get("category_id")
    feed = data.get("feed", {})

    if not category_id:
        return None, None, {"error": "Category ID is required"}

    if not feed.get("id"):
        return None, None, {"error": "Feed ID is required"}

    if not feed.get("title"):
        return None, None, {"error": "Feed title is required"}

    if not feed.get("url"):
        return None, None, {"error": "Feed URL is required"}

    feed_obj = {
        "id": feed.get("id"),
        "title": feed.get("title"),
        "url": feed.get("url")
    }

    return category_id, feed_obj, None


# -------------------------
# Category functions
# -------------------------

def add_category_db(user_id, data):
    error = require_user(user_id)
    if error:
        return error

    category, error = validate_category_data(data)
    if error:
        return error

    with engine.begin() as conn:
        result = conn.execute(
            text("""
                UPDATE users
                SET categories = categories || CAST(:category AS jsonb)
                WHERE id = :user_id
                AND NOT EXISTS (
                    SELECT 1
                    FROM jsonb_array_elements(categories) AS existing_category
                    WHERE existing_category ->> 'id' = :category_id
                )
            """),
            {
                "category": json.dumps([category]),
                "user_id": user_id,
                "category_id": category["id"],
            }
        )

    if result.rowcount == 0:
        return {"error": "Category already exists"}

    return {
        "message": "Category added successfully",
        "category": category
    }


# -------------------------
# Feed functions
# -------------------------

def add_feed_to_category_db(user_id, data):
    error = require_user(user_id)
    if error:
        return error

    category_id, feed_obj, error = validate_feed_data(data)
    if error:
        return error

    with engine.begin() as conn:
        if not category_exists_db(conn, user_id, category_id):
            return {"error": "Category not found", "category_id": category_id}

        if feed_exists_db(conn, user_id, category_id, feed_obj["id"]):
            return {"error": "Feed already exists", "feed_id": feed_obj["id"]}

        conn.execute(
            text("""
                UPDATE users
                SET categories = (
                    SELECT jsonb_agg(
                        CASE
                            WHEN category ->> 'id' = :category_id THEN
                                jsonb_set(
                                    category,
                                    '{feeds}',
                                    COALESCE(category -> 'feeds', '[]'::jsonb)
                                    || CAST(:feed_array AS jsonb),
                                    true
                                )
                            ELSE category
                        END
                    )
                    FROM jsonb_array_elements(categories) AS category
                )
                WHERE id = :user_id
            """),
            {
                "user_id": user_id,
                "category_id": category_id,
                "feed_array": json.dumps([feed_obj])
            }
        )

    return {
        "message": "Feed added successfully",
        "feed": feed_obj
    }


def remove_feed_from_category_db(user_id, data):
    error = require_user(user_id)
    if error:
        return error

    category_id = data.get("category_id")
    feed_id = data.get("feed")['id']

    if not category_id:
        return {"error": "Category ID is required"}

    if not feed_id:
        return {"error": "Feed ID is required"}

    with engine.begin() as conn:
        if not category_exists_db(conn, user_id, category_id):
            return {"error": "Category not found", "category_id": category_id}

        if not feed_exists_db(conn, user_id, category_id, feed_id):
            return {"error": "Feed not found", "feed_id": feed_id}

        conn.execute(
            text("""
                UPDATE users
                SET categories = (
                    SELECT jsonb_agg(
                        CASE
                            WHEN category ->> 'id' = :category_id THEN
                                jsonb_set(
                                    category,
                                    '{feeds}',
                                    (
                                        SELECT COALESCE(jsonb_agg(feed_item), '[]'::jsonb)
                                        FROM jsonb_array_elements(
                                            COALESCE(category -> 'feeds', '[]'::jsonb)
                                        ) AS feed_item
                                        WHERE feed_item ->> 'id' <> :feed_id
                                    ),
                                    true
                                )
                            ELSE category
                        END
                    )
                    FROM jsonb_array_elements(categories) AS category
                )
                WHERE id = :user_id
            """),
            {
                "user_id": user_id,
                "category_id": category_id,
                "feed_id": feed_id
            }
        )

    return {
        "message": "Feed removed successfully",
        "feed_id": feed_id
    }



# -------------------------
# User Fuctions
# -------------------------

def retrieve_user_by_id(id):
    with engine.begin() as conn:
        result = conn.execute(
            text("""
                SELECT *
                FROM users
                WHERE id = :id
                LIMIT 1;
            """),
            {
                "id": id,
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

def create_user(user,privilege=10):
    username = user.get("username")
    password = user.get("password")



    name = user.get("name")
    email = user.get("email")
    categories = user.get("categories", [])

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
                categories,
                privilege
            )
            VALUES (
                :username,
                :password_hash,
                :name,
                :email,
                CAST(:categories AS jsonb),
                :privilege
            )
            RETURNING id, username, name, email, categories, created_at;
        """), {
            "username": username,
            "password_hash": password_hash,
            "name": name,
            "email": email,
            "categories": json.dumps(categories),
            "privilege": privilege
        })

        return dict(result.fetchone()._mapping)
