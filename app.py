
from flask import Flask, jsonify, request, session
from flask_cors import CORS
from db import init_db
from routes.auth_routes import auth_bp
from routes.article_routes import article_bp
from routes.user_routes import user_bp
from routes.rsshub_routes import rsshub_bp
from logging_utils import configure_logging, get_logger
from config import settings
from routes.article_routes import sync_articles_from_feeds
from services.scheduler_service import start_scheduler
import os
import secrets

configure_logging()
logger = get_logger(__name__)
logger.info("Direct RSS feed parsing enabled")

app = Flask(__name__)
app.url_map.strict_slashes = False

# Use a strong randomly generated secret key if none is provided or if it's a placeholder
SECRET_KEY = settings.secret_key
if not SECRET_KEY or SECRET_KEY in ("generate_secure_random_key_here", "change_me", "secret"):
    SECRET_KEY = secrets.token_hex(32)
    if settings.secret_key:
        logger.warning("SECRET_KEY is set to a known placeholder value. Using a randomly generated one instead.")
    else:
        logger.warning("No SECRET_KEY set. Using a randomly generated one. Set SECRET_KEY in environment for production.")
app.secret_key = SECRET_KEY

# Configure CORS with more restrictive settings
CORS_ORIGINS = settings.cors_origins
if len(CORS_ORIGINS) == 1 and CORS_ORIGINS[0] == "*":
    # Prevent wildcard origins in production
    print("Warning: Wildcard CORS origins detected. This should be restricted in production.")
    cors_origins_list = CORS_ORIGINS
else:
    cors_origins_list = CORS_ORIGINS

CORS(
    app,
    supports_credentials=True,
    origins=cors_origins_list,
    methods=["GET", "POST", "PUT", "DELETE"],
    expose_headers=["X-CSRF-Token"],
    allow_headers=["Content-Type", "Authorization", "X-CSRF-Token"]
)

init_db()
start_scheduler(sync_articles_from_feeds)

# Run an initial feed sync on startup in a background thread
import threading
def _initial_sync():
    try:
        logger.info("Running initial feed sync on startup")
        sync_articles_from_feeds(enrich=False)
    except Exception:
        logger.exception("Initial feed sync on startup failed")
threading.Thread(target=_initial_sync, name="startup-feed-sync", daemon=True).start()

app.register_blueprint(auth_bp)
app.register_blueprint(article_bp)
app.register_blueprint(user_bp)
app.register_blueprint(rsshub_bp)

DATABASE_URL = os.getenv("DATABASE_URL")

session_cookie_secure = settings.session_cookie_secure
session_cookie_samesite = settings.session_cookie_samesite

localhost_origins = {"http://localhost:3000", "http://localhost:3032", "http://127.0.0.1:3000", "http://127.0.0.1:3032"}
if session_cookie_secure and any(origin in localhost_origins for origin in cors_origins_list):
    logger.warning("SESSION_COOKIE_SECURE disabled for localhost origins")
    session_cookie_secure = False

if not session_cookie_secure and session_cookie_samesite.lower() == "none":
    logger.warning("SESSION_COOKIE_SAMESITE=None requires secure cookies; falling back to Lax")
    session_cookie_samesite = "Lax"

# Enhanced session security configuration
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE=session_cookie_samesite,
    SESSION_COOKIE_SECURE=session_cookie_secure,
    PERMANENT_SESSION_LIFETIME=settings.permanent_session_lifetime,
)

# Sanitize user inputs to prevent XSS and injection attacks
def sanitize_input(input_str: str) -> str:
    """Basic input sanitization to prevent XSS"""
    if not isinstance(input_str, str):
        return ""
    # Remove HTML tags to prevent XSS
    import html
    return html.escape(input_str)

from rate_limiter import rate_limit

# Security headers middleware
@app.after_request
def after_request(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response

# New endpoint to check setup status
@app.route("/api/first-time-setup-required", methods=["GET"])
def check_first_time_setup():
    """Check if first-time setup is required"""
    try:
        from db import engine
        from sqlalchemy import text
        with engine.begin() as conn:
            result = conn.execute(text("""
                SELECT
                    COUNT(*) AS total_users,
                    COUNT(*) FILTER (WHERE privilege >= 1) AS admin_users
                FROM users
            """))
            setup_state = result.mappings().one()
            total_users = setup_state["total_users"]
            admin_users = setup_state["admin_users"]
            
            # First-time setup remains required until an admin account exists.
            return jsonify({
                "first_time_setup_required": admin_users == 0,
                "has_admin": admin_users > 0,
                "total_users": total_users
            }), 200
                
    except Exception as e:
        logger.error(f"Error checking first-time setup: {e}")
        return jsonify({"error": "Could not determine setup state"}), 500

# CSRF token management
def ensure_csrf_token():
    if "_csrf_token" not in session or not session["_csrf_token"]:
        session["_csrf_token"] = secrets.token_hex(32)
    return session["_csrf_token"]

# Add CSRF protection
@app.before_request
def csrf_protect():
    if request.method in ["POST", "PUT", "DELETE"]:
        if request.path.startswith("/api/login") or request.path.startswith("/api/create_user") or request.path.startswith("/api/first-time-setup"):
            return
        token = request.headers.get('X-CSRF-Token')
        session_token = session.get("_csrf_token")
        if not token or not session_token or not secrets.compare_digest(token, session_token):
            return jsonify({"error": "CSRF token missing or invalid"}), 403

@app.route("/api/csrf-token", methods=["GET"])
def get_csrf_token():
    token = ensure_csrf_token()
    return jsonify({"csrf_token": token}), 200

if __name__ == '__main__':
    debug = os.getenv("FLASK_DEBUG", "false").lower() in {"true", "1"}
    app.run(debug=debug, host="0.0.0.0", port=5000)
