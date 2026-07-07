
from flask import Flask
from flask_cors import CORS
from db import init_db
from routes.auth_routes import auth_bp
from routes.article_routes import article_bp
from routes.user_routes import user_bp
import os
app = Flask(__name__)
# Initialize CORS for the entire app
# This allows requests from ANY origin (* means all origins)

app.secret_key = os.getenv("SECRET_KEY", "dev-secret-key-change-later")

CORS(
    app,
    supports_credentials=True,
    origins=["http://localhost:3000"]
)

init_db()

app.register_blueprint(auth_bp)
app.register_blueprint(article_bp)
app.register_blueprint(user_bp)
#TODO HIde these for security purposes

DATABASE_URL = os.getenv("DATABASE_URL")

app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=False
)







if __name__ == '__main__':

    app.run(debug=True, host="0.0.0.0", port=5000)
