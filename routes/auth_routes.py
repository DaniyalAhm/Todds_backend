from flask import Blueprint, jsonify, request, session
from werkzeug.security import check_password_hash
from services.users_service import create_user, retrieve_user, retrieve_user_by_id
from logging_utils import get_logger
from rate_limiter import rate_limit
import secrets

logger = get_logger(__name__)


auth_bp = Blueprint("auth", __name__, url_prefix="/api")


def get_setup_state():
    from db import engine
    from sqlalchemy import text

    with engine.begin() as conn:
        result = conn.execute(text("""
            SELECT
                COUNT(*) AS total_users,
                COUNT(*) FILTER (WHERE privilege >= 1) AS admin_users
            FROM users
        """))
        state = result.mappings().one()

    return {
        "total_users": state["total_users"],
        "admin_users": state["admin_users"],
    }


@auth_bp.route("/login", methods=["POST"])
@rate_limit
def login():
    data = request.get_json()

    username = data.get("username")
    password = data.get("password")

    if not username or not password:
        return jsonify({"error": "Username and password are required"}), 400

    # Check if account is blocked
    user = retrieve_user(username)

    if not user:
        return jsonify({"error": "Incorrect username or password"}), 401

    if not check_password_hash(user["password_hash"], password):
        return jsonify({"error": "Incorrect username or password"}), 401
    
    # Check if user is pending approval
    if user.get("privilege", 0) < 0:
        return jsonify({"error": "Account pending admin approval"}), 403
    
    # Clear sensitive session data
    session.clear()
    session.permanent = True
    
    # Set secure session variables
    session["user_id"] = user["id"]
    session["username"] = user["username"]
    
    # Generate a fresh CSRF token for the session
    session["_csrf_token"] = secrets.token_hex(32)

    try:
        setup_state = get_setup_state()
        if setup_state["admin_users"] == 0:
            session.clear()
            return jsonify({
                "error": "First-time setup required",
                "redirect": "/first-time-setup"
            }), 403
    except Exception as e:
        logger.error(f"Error during first-time check: {e}")
    
    return jsonify({
        "message": "Signed in successfully",
        "user": {
            "id": user["id"],
            "public_id": user["public_id"],
            "username": user["username"],
            "name": user["name"],
            "email": user["email"],
            "privilege": user["privilege"],
            "categories": user["categories"],
        },
        "csrf_token": session["_csrf_token"],
    }), 200


@auth_bp.route("/create_user", methods=["POST"])
def create_user_route():
    user = request.get_json()

    if not user:
        return jsonify({"error": "Missing JSON body"}), 400

    required_fields = ["username", "password", "email"]

    for field in required_fields:
        if not user.get(field):
            return jsonify({"error": f"Missing required field: {field}"}), 400

    password = user.get("password")
    confirm_password = user.get("confirmPassword")
    if confirm_password is not None and password != confirm_password:
        return jsonify({"error": "Passwords do not match"}), 400

    # Additional password security checks
    if len(password) < 8:
        return jsonify({"error": "Password must be at least 8 characters"}), 400
    
    if len(user["username"]) > 50:
        return jsonify({"error": "Username too long"}), 400
        
    # Prevent username enumeration by not revealing if user exists
    existing_user = retrieve_user(user["username"])
    if existing_user:
        return jsonify({"error": "Username already taken"}), 409

    try:
        from db import engine
        from sqlalchemy import text

        setup_state = get_setup_state()
        if setup_state["admin_users"] == 0:
            return jsonify({
                "error": "First-time setup must be completed before sign up",
                "redirect": "/first-time-setup"
            }), 403
        else:
            # Subsequent users start as pending (privilege -1) until admin approves
            new_user = create_user({**user, "privilege": -1})

        safe_user = {k: v for k, v in new_user.items() if k != "password_hash"}

        return jsonify({
            "message": "Account created. Awaiting admin approval.",
            "user": safe_user
        }), 201

    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    except Exception:
        # Don't expose internal error information to user
        return jsonify({"error": "Could not create user"}), 500


@auth_bp.route("/first-time-setup", methods=["POST"])
def first_time_setup():
    """Handle first-time admin setup"""
    data = request.get_json()
    
    username = data.get("username")
    password = data.get("password") 
    confirm_password = data.get("confirmPassword")
    email = data.get("email")
    name = data.get("name")
    
    if not all([username, password, email, name]):
        return jsonify({"error": "All fields are required"}), 400

    if confirm_password is not None and password != confirm_password:
        return jsonify({"error": "Passwords do not match"}), 400
        
    # Validate password
    if len(password) < 8:
        return jsonify({"error": "Password must be at least 8 characters"}), 400
    
    # Check that no users exist yet (first-time setup)
    from db import engine
    from sqlalchemy import text
    try:
        setup_state = get_setup_state()
        if setup_state["admin_users"] > 0:
            return jsonify({"error": "First-time setup has already been completed"}), 400
        if setup_state["total_users"] > 0:
            return jsonify({"error": "Users already exist without an admin. Resolve data state before setup."}), 409
    except Exception as e:
        logger.error(f"Error during first-time setup check: {e}")
        return jsonify({"error": "Unable to verify setup state"}), 500
    
    # Create the initial admin user
    try:
        # We'll use the create_user function but directly set privilege=1 for admin
        new_user = create_user({
            "username": username,
            "password": password,
            "email": email,
            "name": name,
            "privilege": 1  # Make this user an admin
        })
        
        return jsonify({
            "message": "First-time setup completed successfully",
            "user": {
                "id": new_user["id"],
                "public_id": new_user["public_id"],
                "username": new_user["username"],
                "name": new_user["name"],
                "email": new_user["email"],
                "privilege": 1,
                "categories": new_user["categories"]
            }
        }), 201
        
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    except Exception as e:
        logger.error(f"Error during first-time setup: {e}")
        return jsonify({"error": "Could not complete first-time setup"}), 500


@auth_bp.route("/pending-users", methods=["GET"])
def get_pending_users():
    """Get all users who need admin approval"""
    # This endpoint requires admin privilege
    session_user_id = session.get("user_id")
    if not session_user_id:
        return jsonify({"error": "Not authenticated"}), 401
    
    from services.users_service import require_admin
    admin_check = require_admin(session_user_id)
    if admin_check:
        status = 401 if admin_check.get("error") == "Not authenticated" else 403
        return jsonify(admin_check), status
        
    try:
        # Return users with privilege less than 0 (pending)
        from db import engine
        from sqlalchemy import text
        with engine.begin() as conn:
            result = conn.execute(text("""
                SELECT id, public_id, username, name, email, created_at
                FROM users
                WHERE privilege < 0
                ORDER BY created_at DESC
            """))
            
            pending_users = [dict(row._mapping) for row in result]
            
        return jsonify({"pending_users": pending_users}), 200
    except Exception as e:
        logger.error(f"Error getting pending users: {e}")
        return jsonify({"error": "Could not retrieve pending users"}), 500


@auth_bp.route("/approve-user/<int:target_user_id>", methods=["POST"])
def approve_user(target_user_id):
    """Approve a user for access (admin only)"""
    session_user_id = session.get("user_id")
    if not session_user_id:
        return jsonify({"error": "Not authenticated"}), 401
    
    from services.users_service import require_admin
    admin_check = require_admin(session_user_id)
    if admin_check:
        status = 401 if admin_check.get("error") == "Not authenticated" else 403
        return jsonify(admin_check), status
        
    try:
        from db import engine
        from sqlalchemy import text
        with engine.begin() as conn:
            result = conn.execute(text("""
                UPDATE users SET privilege = 0 WHERE id = :user_id AND privilege < 0
                RETURNING id, username
            """), {"user_id": target_user_id})
            
            updated = result.fetchone()
            if not updated:
                return jsonify({"error": "User not found or already approved"}), 404
                
        return jsonify({"message": f"User approved", "username": updated.username}), 200
    except Exception as e:
        logger.error(f"Error approving user: {e}")
        return jsonify({"error": "Could not approve user"}), 500
