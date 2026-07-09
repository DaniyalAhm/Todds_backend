import os
from flask import Blueprint, jsonify, request, session
import requests
from services.http_client import HTTP_SESSION

rsshub_bp = Blueprint("rsshub", __name__, url_prefix="/api/rsshub")

RSSHUB_BASE = os.getenv("RSSHUB_URL", "http://localhost:1200")
RSSHUB_BASE = RSSHUB_BASE.rstrip("/")

ALLOWED_ROUTE_CHARS = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-._~/@")


@rsshub_bp.route("/health", methods=["GET"])
def health():
    try:
        r = HTTP_SESSION.get(f"{RSSHUB_BASE}/healthz", timeout=5)
        return jsonify({"status": "ok" if r.status_code == 200 else "error", "code": r.status_code})
    except requests.RequestException:
        return jsonify({"status": "unreachable"}), 502


@rsshub_bp.route("/resolve", methods=["POST"])
def resolve():
    if "user_id" not in session:
        return jsonify({"error": "Authorization required"}), 401
    data = request.get_json(silent=True) or {}
    route = (data.get("route") or "/").strip().lstrip("/")

    if any(c not in ALLOWED_ROUTE_CHARS for c in route):
        return jsonify({"status": "error", "message": "Invalid route characters"}), 400

    requested_name = (data.get("name") or "").strip()
    url = f"{RSSHUB_BASE}/{route}"

    try:
        r = HTTP_SESSION.get(url, timeout=30)
        content_type = r.headers.get("content-type", "")

        if r.status_code == 200 and ("xml" in content_type or "json" in content_type):
            return jsonify({
                "status": "ok",
                "url": url,
                "title": requested_name or route.split("/")[-1].replace("-", " ").title(),
                "route": route,
                "source_kind": "rsshub",
                "content_type": content_type,
            })

        if r.status_code == 503:
            return jsonify({
                "status": "error",
                "url": url,
                "message": "RSSHUB returned 503 — the source website could not be reached. Try a different route.",
            })

        return jsonify({
            "status": "error",
            "url": url,
            "message": f"RSSHUB returned HTTP {r.status_code}",
        })

    except requests.Timeout:
        return jsonify({
            "status": "error",
            "url": url,
            "message": "Request timed out — RSSHUB could not reach this source within 30 seconds",
        })
    except requests.RequestException:
        return jsonify({"status": "error", "url": url, "message": "RSSHUB request failed"}), 502
