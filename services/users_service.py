import json
import uuid

from flask import jsonify
from sqlalchemy import text
from werkzeug.security import generate_password_hash
from db import engine
from logging_utils import get_recent_logs
from services.feed_registry import rebuild_feed_registry, get_feed_registry
from services.miniflux_service import delete_feed as delete_miniflux_feed, ensure_feed, miniflux_enabled

DEFAULT_CATEGORIES_KEY = "default_categories"


# -------------------------
# Shared helpers
# -------------------------

def require_user(user_id):
    if not user_id:
        return {"error": "Not authenticated"}
    return None


def require_admin(user_id):
    user = retrieve_user_by_id(user_id)
    if not user:
        return {"error": "Not authenticated"}
    if (user.get("privilege") or 0) < 1:
        return {"error": "Admin access required"}
    return None


def update_user_privilege(user_id, privilege_level):
    """Update a user's privilege level"""
    with engine.begin() as conn:
        result = conn.execute(
            text("""
                UPDATE users
                SET privilege = :privilege
                WHERE id = :user_id
                RETURNING id, username, privilege
            """),
            {
                "user_id": user_id,
                "privilege": privilege_level
            }
        )
        return dict(result.fetchone()._mapping) if result.rowcount > 0 else None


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


def feed_url_exists_in_any_category_db(conn, user_id, feed_url):
    return conn.execute(
        text("""
            SELECT EXISTS (
                SELECT 1
                FROM jsonb_array_elements(categories) AS category,
                     jsonb_array_elements(
                        COALESCE(category -> 'feeds', '[]'::jsonb)
                     ) AS feed_item
                WHERE feed_item ->> 'url' = :feed_url
            )
            FROM users
            WHERE id = :user_id
        """),
        {
            "user_id": user_id,
            "feed_url": feed_url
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


def normalize_categories(categories):
    if isinstance(categories, str):
        categories = json.loads(categories)
    return categories or []


def get_default_categories():
    if engine is None:
        return []
    with engine.begin() as conn:
        row = conn.execute(text("""
            SELECT value
            FROM app_settings
            WHERE key = :key
        """), {"key": DEFAULT_CATEGORIES_KEY}).scalar()

    if row is None:
        return []

    categories = json.loads(row) if isinstance(row, str) else row
    return normalize_categories(categories)


def merge_default_categories(categories, default_categories=None):
    default_categories = normalize_categories(default_categories if default_categories is not None else get_default_categories())
    merged = [dict(category) for category in normalize_categories(categories)]
    existing_ids = {
        category.get("id")
        for category in merged
        if isinstance(category, dict) and category.get("id")
    }

    for category in default_categories:
        if not isinstance(category, dict):
            continue
        category_id = category.get("id")
        if not category_id or category_id in existing_ids:
            continue
        merged.append({
            "id": category_id,
            "name": category.get("name") or category_id,
            "feeds": [],
        })
        existing_ids.add(category_id)

    return merged


def apply_default_categories_to_all_users(default_categories):
    normalized_defaults = normalize_categories(default_categories)
    with engine.begin() as conn:
        users = conn.execute(text("""
            SELECT id, categories
            FROM users
            ORDER BY id
        """)).mappings().all()

        for user in users:
            categories = normalize_categories(user.get("categories"))
            merged = merge_default_categories(categories, normalized_defaults)
            if merged == categories:
                continue
            conn.execute(text("""
                UPDATE users
                SET categories = CAST(:categories AS jsonb)
                WHERE id = :user_id
            """), {
                "user_id": user["id"],
                "categories": json.dumps(merged),
            })

    rebuild_feed_registry()


def update_default_categories(categories):
    normalized = []
    seen_ids = set()

    for item in normalize_categories(categories):
        category, error = validate_category_data(item or {})
        if error:
            raise ValueError(error["error"])
        if category["id"] in seen_ids:
            raise ValueError("Default category ids must be unique")
        seen_ids.add(category["id"])
        normalized.append(category)

    with engine.begin() as conn:
        conn.execute(text("""
            INSERT INTO app_settings (key, value, updated_at)
            VALUES (:key, CAST(:value AS jsonb), CURRENT_TIMESTAMP)
            ON CONFLICT (key) DO UPDATE SET
                value = EXCLUDED.value,
                updated_at = CURRENT_TIMESTAMP
        """), {
            "key": DEFAULT_CATEGORIES_KEY,
            "value": json.dumps(normalized),
        })

    apply_default_categories_to_all_users(normalized)
    return normalized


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

    try:
        request_limit = int(feed.get("request_limit", 50))
    except (TypeError, ValueError):
        return None, None, {"error": "Request limit must be a number"}

    if request_limit < 1 or request_limit > 200:
        return None, None, {"error": "Request limit must be between 1 and 200"}

    feed_obj = {
        "id": feed.get("id"),
        "title": feed.get("title"),
        "url": feed.get("url"),
        "type": feed.get("type") or "rss",
        "source_kind": feed.get("source_kind") or "direct",
        "route": feed.get("route"),
        "miniflux_feed_id": feed.get("miniflux_feed_id"),
        "request_limit": request_limit,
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


def remove_category_db(user_id, category_id):
    error = require_user(user_id)
    if error:
        return error

    if not category_id:
        return {"error": "Category ID is required"}

    if any(category.get("id") == category_id for category in get_default_categories()):
        return {"error": "Default categories cannot be removed", "category_id": category_id}

    with engine.begin() as conn:
        existing_categories = conn.execute(text("""
            SELECT categories
            FROM users
            WHERE id = :user_id
        """), {"user_id": user_id}).scalar()

        if existing_categories is None:
            return {"error": "User not found"}

        categories = json.loads(existing_categories) if isinstance(existing_categories, str) else existing_categories
        categories = categories or []

        updated_categories = [
            category for category in categories
            if isinstance(category, dict) and category.get("id") != category_id
        ]

        if len(updated_categories) == len(categories):
            return {"error": "Category not found", "category_id": category_id}

        conn.execute(text("""
            UPDATE users
            SET categories = CAST(:categories AS jsonb)
            WHERE id = :user_id
        """), {
            "user_id": user_id,
            "categories": json.dumps(updated_categories),
        })

    rebuild_feed_registry()
    return {
        "message": "Category removed successfully",
        "category_id": category_id,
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

    if miniflux_enabled():
        miniflux_feed = ensure_feed(feed_obj["url"], feed_obj["title"])
        feed_obj["miniflux_feed_id"] = miniflux_feed.get("id")

    with engine.begin() as conn:
        if not category_exists_db(conn, user_id, category_id):
            return {"error": "Category not found", "category_id": category_id}

        if feed_exists_db(conn, user_id, category_id, feed_obj["id"]):
            return {"error": "Feed already exists in this category", "feed_id": feed_obj["id"]}

        if feed_url_exists_in_any_category_db(conn, user_id, feed_obj["url"]):
            return {"error": "A feed with this URL already exists in one of your categories", "feed_url": feed_obj["url"]}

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
    rebuild_feed_registry()

    return {
        "message": "Feed added successfully",
        "feed": feed_obj
    }


def remove_feed_from_category_db(user_id, data):
    error = require_user(user_id)
    if error:
        return error

    category_id = data.get("category_id")
    feed_payload = data.get("feed") or {}
    feed_id = feed_payload['id']
    feed_url = feed_payload.get("url")
    miniflux_feed_id = feed_payload.get("miniflux_feed_id")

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
    rebuild_feed_registry()

    if miniflux_enabled() and miniflux_feed_id and feed_url:
        remaining = get_feed_registry()
        if not any(feed.get("url") == feed_url for feed in remaining):
            try:
                delete_miniflux_feed(int(miniflux_feed_id))
            except Exception:
                print(f"Warning: Could not delete Miniflux feed {miniflux_feed_id}")

    return {
        "message": "Feed removed successfully",
        "feed_id": feed_id
    }


def update_feed_request_limit_db(feed_url: str, request_limit: int):
    if not feed_url:
        return {"error": "Feed URL is required"}

    if request_limit < 1 or request_limit > 200:
        return {"error": "Request limit must be between 1 and 200"}

    updated_any = False
    with engine.begin() as conn:
        users = conn.execute(text("""
            SELECT id, categories
            FROM users
            ORDER BY id
        """)).mappings().all()

        for user in users:
            categories = user.get("categories") or []
            if isinstance(categories, str):
                categories = json.loads(categories)

            changed = False
            for category in categories:
                if not isinstance(category, dict):
                    continue
                for feed in category.get("feeds", []):
                    if isinstance(feed, dict) and (feed.get("url") or "").strip() == feed_url:
                        feed["request_limit"] = request_limit
                        changed = True

            if changed:
                conn.execute(text("""
                    UPDATE users
                    SET categories = CAST(:categories AS jsonb)
                    WHERE id = :user_id
                """), {
                    "user_id": user["id"],
                    "categories": json.dumps(categories),
                })
                updated_any = True

        if updated_any:
            conn.execute(text("""
                UPDATE feed_sources
                SET request_limit = :request_limit,
                    updated_at = CURRENT_TIMESTAMP
                WHERE url = :feed_url
            """), {
                "feed_url": feed_url,
                "request_limit": request_limit,
            })

    if not updated_any:
        return {"error": "Feed not found"}

    rebuild_feed_registry()
    return {"message": "Feed request limit updated", "url": feed_url, "request_limit": request_limit}



# -------------------------
# User Functions
# -------------------------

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

    if not user:
        return None
    user = dict(user)
    user["categories"] = merge_default_categories(user.get("categories"))
    return user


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

    if not user:
        return None
    user = dict(user)
    merged_categories = merge_default_categories(user.get("categories"))
    if merged_categories != normalize_categories(user.get("categories")):
        with engine.begin() as conn:
            conn.execute(text("""
                UPDATE users
                SET categories = CAST(:categories AS jsonb)
                WHERE id = :id
            """), {"id": id, "categories": json.dumps(merged_categories)})
    user["categories"] = merged_categories
    return user


def retrieve_user_by_public_id(public_id):
    with engine.begin() as conn:
        result = conn.execute(
            text("""
                SELECT *
                FROM users
                WHERE public_id = :public_id
                LIMIT 1;
            """),
            {
                "public_id": public_id,
            }
        )
        user = result.mappings().first()

    if not user:
        return None
    user = dict(user)
    user["categories"] = merge_default_categories(user.get("categories"))
    return user

def get_all_feed_sources():
    """Collect all unique RSS feed URLs from the shared feed registry."""
    try:
        return get_feed_registry()
    except Exception as e:
        print(f"Error collecting feed sources: {e}")
        return []


def admin_overview():
    with engine.begin() as conn:
        totals = conn.execute(text("""
            SELECT
                (SELECT COUNT(*) FROM users) AS total_users,
                (SELECT COUNT(*) FROM articles) AS total_articles,
                (SELECT COUNT(*) FROM feed_sources) AS total_feed_sources
        """)).mappings().one()

        users = conn.execute(text("""
            SELECT id, public_id, username, name, email, privilege, created_at
            FROM users
            ORDER BY created_at DESC, id DESC
        """)).mappings().all()

    return {
        "totals": dict(totals),
        "recent_users": [dict(user) for user in users[:10]],
        "logs": get_recent_logs(limit=50),
    }


def admin_users():
    with engine.begin() as conn:
        result = conn.execute(text("""
            SELECT id, public_id, username, name, email, privilege, categories, created_at
            FROM users
            ORDER BY created_at DESC, id DESC
        """))
        users = [dict(row._mapping) for row in result]

    return users


def admin_logs(limit: int = 100):
    return get_recent_logs(limit=limit)

def create_user(user, privilege=0):
    username = user.get("username")
    password = user.get("password")

    if not username or not password or not user.get("email"):
        raise ValueError("username, password, and email are required")

    if len(password) < 8:
        raise ValueError("Password must be at least 8 characters")

    name = user.get("name")
    email = user.get("email")
    categories = merge_default_categories(user.get("categories", []))
    # Allow privilege override from user dict
    effective_privilege = user.get("privilege", privilege)

    password_hash = generate_password_hash(password)

    with engine.begin() as conn:
        result = conn.execute(text("""
            INSERT INTO users (
                username,
                public_id,
                password_hash,
                name,
                email,
                categories,
                privilege
            )
            VALUES (
                :username,
                :public_id,
                :password_hash,
                :name,
                :email,
                CAST(:categories AS jsonb),
                :privilege
            )
            RETURNING id, public_id, username, name, email, categories, privilege, created_at;
        """), {
            "username": username,
            "public_id": uuid.uuid4().hex,
            "password_hash": password_hash,
            "name": name,
            "email": email,
            "categories": json.dumps(categories),
            "privilege": effective_privilege
        })

        return dict(result.fetchone()._mapping)
