from flask import Blueprint, jsonify, request, session
from services.users_service import (
    add_category_db,
    add_feed_to_category_db,
    admin_logs,
    admin_overview,
    admin_users,
    get_all_feed_sources,
    get_default_categories,
    remove_category_db,
    remove_feed_from_category_db,
    require_admin,
    retrieve_user_by_id,
    update_default_categories,
    update_feed_request_limit_db,
)
from services.rss_service import fetch_articles_from_feeds
from services.miniflux_service import discover as miniflux_discover, miniflux_enabled
from services.scheduler_service import get_ingest_schedule, update_ingest_schedule


user_bp = Blueprint("user", __name__, url_prefix="/api")


def current_user_id():
    return session.get("user_id")


@user_bp.route("/add_categories", methods=["POST"])
def add_categories():
    user_id = current_user_id()
    if not user_id:
        return jsonify({"error": "Authorization required"}), 401

    data = request.get_json()
    response = add_category_db(user_id, data.get('category'))
    return jsonify(response), 200

@user_bp.route("/add_feed", methods=["POST"])
def add_feed_to_category():
    user_id = current_user_id()
    if not user_id:
        return jsonify({"error": "Authorization required"}), 401

    data = request.get_json()
    response = add_feed_to_category_db(user_id, data)
    if "error" in response:
        return jsonify(response), 400
    
    return jsonify(response), 200

@user_bp.route("/remove_feed", methods=["POST"])
def remove_feed_to_category():
    user_id = current_user_id()
    if not user_id:
        return jsonify({"error": "Authorization required"}), 401

    data = request.get_json()
    response = remove_feed_from_category_db(user_id, data)
    return jsonify(response), 200


@user_bp.route("/remove_category", methods=["POST"])
def remove_category():
    user_id = current_user_id()
    if not user_id:
        return jsonify({"error": "Authorization required"}), 401

    data = request.get_json(silent=True) or {}
    category_id = data.get("category_id")
    response = remove_category_db(user_id, category_id)
    if "error" in response:
        return jsonify(response), 404 if response.get("error") == "Category not found" else 400
    return jsonify(response), 200


@user_bp.route("/get_user/", methods=["GET"])
def get_user_info():
    user_id = current_user_id()
    if not user_id:
        return jsonify({'error':'Authorization required'}), 401

    response = retrieve_user_by_id(user_id)

    if not response:
        return jsonify({'error':'Authorization required'}), 401

    response.pop("password_hash", None)

    return jsonify({
        'message': "Info received successfully",
        'data': response
    })


@user_bp.route("/feed_sources", methods=["GET"])
def get_feed_sources():
    if "user_id" not in session:
        return jsonify({"error": "Authorization required"}), 401

    return jsonify({
        "message": "Feed sources retrieved successfully",
        "data": get_all_feed_sources(),
    }), 200


@user_bp.route("/discover_feed", methods=["POST"])
def discover_feed():
    if "user_id" not in session:
        return jsonify({"error": "Authorization required"}), 401
    data = request.get_json(silent=True) or {}
    url = (data.get("url") or "").strip()
    if not url:
        return jsonify({"error": "URL is required"}), 400
    if not url.startswith(("http://", "https://")):
        return jsonify({"error": "Invalid URL scheme"}), 400
    if not miniflux_enabled():
        return jsonify({"error": "Miniflux is not configured"}), 503
    try:
        return jsonify({
            "message": "Feed discovery completed",
            "data": miniflux_discover(url),
        }), 200
    except Exception:
        return jsonify({"error": "Feed discovery failed"}), 502


@user_bp.route("/admin/overview", methods=["GET"])
def get_admin_overview():
    if "user_id" not in session:
        return jsonify({"error": "Authorization required"}), 401

    error = require_admin(session["user_id"])
    if error:
        return jsonify(error), 403

    return jsonify({
        "message": "Admin overview retrieved successfully",
        "data": admin_overview(),
    }), 200


@user_bp.route("/admin/users", methods=["GET"])
def get_admin_users():
    if "user_id" not in session:
        return jsonify({"error": "Authorization required"}), 401

    error = require_admin(session["user_id"])
    if error:
        return jsonify(error), 403

    return jsonify({
        "message": "Admin users retrieved successfully",
        "data": admin_users(),
    }), 200


@user_bp.route("/admin/logs", methods=["GET"])
def get_admin_logs():
    if "user_id" not in session:
        return jsonify({"error": "Authorization required"}), 401

    error = require_admin(session["user_id"])
    if error:
        return jsonify(error), 403

    limit = request.args.get("limit", default=100, type=int) or 100
    return jsonify({
        "message": "Admin logs retrieved successfully",
        "data": admin_logs(limit=min(limit, 200)),
    }), 200


@user_bp.route("/admin/feed-request-limit", methods=["POST"])
def update_feed_request_limit():
    if "user_id" not in session:
        return jsonify({"error": "Authorization required"}), 401

    error = require_admin(session["user_id"])
    if error:
        return jsonify(error), 403

    data = request.get_json(silent=True) or {}
    feed_url = (data.get("url") or "").strip()
    request_limit = data.get("request_limit")

    try:
        request_limit = int(request_limit)
    except (TypeError, ValueError):
        return jsonify({"error": "Request limit must be a number"}), 400

    result = update_feed_request_limit_db(feed_url, request_limit)
    if "error" in result:
        return jsonify(result), 404 if result["error"] == "Feed not found" else 400

    return jsonify(result), 200


@user_bp.route("/admin/default-categories", methods=["GET"])
def get_default_categories_route():
    if "user_id" not in session:
        return jsonify({"error": "Authorization required"}), 401

    error = require_admin(session["user_id"])
    if error:
        return jsonify(error), 403

    return jsonify({
        "message": "Default categories retrieved successfully",
        "data": get_default_categories(),
    }), 200


@user_bp.route("/admin/default-categories", methods=["POST"])
def update_default_categories_route():
    if "user_id" not in session:
        return jsonify({"error": "Authorization required"}), 401

    error = require_admin(session["user_id"])
    if error:
        return jsonify(error), 403

    data = request.get_json(silent=True) or {}

    try:
        categories = update_default_categories(data.get("categories") or [])
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    return jsonify({
        "message": "Default categories updated",
        "data": categories,
    }), 200


@user_bp.route("/admin/ingest-schedule", methods=["GET"])
def get_ingest_schedule_route():
    if "user_id" not in session:
        return jsonify({"error": "Authorization required"}), 401

    error = require_admin(session["user_id"])
    if error:
        return jsonify(error), 403

    return jsonify({
        "message": "Ingest schedule retrieved successfully",
        "data": get_ingest_schedule(),
    }), 200


@user_bp.route("/admin/ingest-schedule", methods=["POST"])
def update_ingest_schedule_route():
    if "user_id" not in session:
        return jsonify({"error": "Authorization required"}), 401

    error = require_admin(session["user_id"])
    if error:
        return jsonify(error), 403

    data = request.get_json(silent=True) or {}
    enabled = bool(data.get("enabled"))
    time_utc = (data.get("time_utc") or "").strip()

    try:
        schedule = update_ingest_schedule(enabled=enabled, time_utc=time_utc)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    return jsonify({
        "message": "Ingest schedule updated",
        "data": schedule,
    }), 200


@user_bp.route("/refresh_feed", methods=["POST"])
def refresh_feed():
    """Fetch a specific RSS feed directly."""
    if "user_id" not in session:
        return jsonify({"error": "Authorization required"}), 401
    data = request.get_json()
    feed = data.get("feed", {})
    feed_url = data.get("feed_url") or feed.get("url")
    
    if not feed_url:
        return jsonify({"error": "Feed URL is required"}), 400
    
    if not feed_url.startswith(("http://", "https://")):
        return jsonify({"error": "Invalid URL scheme"}), 400
    
    try:
        feed_payload = {
            "id": feed.get("id"),
            "title": feed.get("title", ""),
            "url": feed_url,
            "type": feed.get("type") or data.get("type") or "rss",
            "source_kind": feed.get("source_kind") or data.get("source_kind") or "direct",
            "route": feed.get("route") or data.get("route"),
        }
        articles = fetch_articles_from_feeds([feed_payload], limit_per_feed=50)
        
        return jsonify({
            "message": f"Retrieved {len(articles)} articles",
            "articles": articles
        }), 200
        
    except Exception:
        return jsonify({"error": "Failed to refresh feed"}), 500

@user_bp.route("/fetch_category_articles", methods=["POST"])
def fetch_category_articles():
    """Fetch articles for a specific category directly from saved RSS feeds."""
    user_id = current_user_id()
    if not user_id:
        return jsonify({"error": "Authorization required"}), 401

    data = request.get_json()
    category_id = data.get("category_id")
    
    if not category_id:
        return jsonify({"error": "Category ID is required"}), 400
    
    try:
        # Get the user's categories
        user_data = retrieve_user_by_id(user_id)
        user_categories = user_data.get('categories', [])
        
        # Find the category that matches the requested ID
        target_category = None
        for cat in user_categories:
            if cat.get('id') == category_id:
                target_category = cat
                break
        
        if not target_category:
            return jsonify({"error": "Category not found"}), 404
        
        feeds = target_category.get("feeds", [])
        rss_feeds = [feed for feed in feeds if feed.get("type", "rss") == "rss"]
        articles = fetch_articles_from_feeds(rss_feeds, limit_per_feed=50)
        articles.sort(key=lambda article: article.get("published") or 0, reverse=True)
        
        return jsonify({
            "message": f"Retrieved {len(articles)} articles",
            "articles": articles
        }), 200
        
    except Exception:
        return jsonify({"error": "Failed to fetch articles"}), 500
