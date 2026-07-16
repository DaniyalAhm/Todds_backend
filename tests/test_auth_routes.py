"""Tests for auth bootstrap and admin authorization flows."""
import os
import sys
import unittest
from unittest.mock import patch

from werkzeug.security import generate_password_hash

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from flask import Flask

from routes.auth_routes import auth_bp


class TestAuthRoutes(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.secret_key = "test-secret"
        self.app.register_blueprint(auth_bp)
        self.client = self.app.test_client()

    @patch("routes.auth_routes.retrieve_user")
    @patch("routes.auth_routes.get_setup_state")
    def test_login_requires_first_time_setup_when_no_admin_exists(self, mock_get_setup_state, mock_retrieve_user):
        mock_retrieve_user.return_value = {
            "id": 1,
            "public_id": "public-1",
            "username": "user",
            "password_hash": generate_password_hash("password123"),
            "name": "User",
            "email": "user@example.com",
            "privilege": 0,
            "categories": [],
        }
        mock_get_setup_state.return_value = {"total_users": 1, "admin_users": 0}

        response = self.client.post("/api/login", json={
            "username": "user",
            "password": "password123",
        })

        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.get_json()["redirect"], "/first-time-setup")

    @patch("routes.auth_routes.retrieve_user")
    @patch("routes.auth_routes.get_setup_state")
    def test_login_succeeds_when_admin_exists(self, mock_get_setup_state, mock_retrieve_user):
        mock_retrieve_user.return_value = {
            "id": 1,
            "public_id": "public-1",
            "username": "admin",
            "password_hash": generate_password_hash("password123"),
            "name": "Admin",
            "email": "admin@example.com",
            "privilege": 1,
            "categories": [],
        }
        mock_get_setup_state.return_value = {"total_users": 1, "admin_users": 1}

        response = self.client.post("/api/login", json={
            "username": "admin",
            "password": "password123",
        })

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["user"]["privilege"], 1)
        set_cookie = response.headers.get("Set-Cookie", "")
        self.assertIn("Expires=", set_cookie)
        with self.client.session_transaction() as session:
            self.assertTrue(session.permanent)

    @patch("routes.auth_routes.retrieve_user")
    @patch("routes.auth_routes.get_setup_state")
    def test_signup_redirects_to_first_time_setup_until_admin_exists(self, mock_get_setup_state, mock_retrieve_user):
        mock_retrieve_user.return_value = None
        mock_get_setup_state.return_value = {"total_users": 0, "admin_users": 0}

        response = self.client.post("/api/create_user", json={
            "username": "user",
            "password": "password123",
            "email": "user@example.com",
            "name": "User",
        })

        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.get_json()["redirect"], "/first-time-setup")

    @patch("routes.auth_routes.create_user")
    @patch("routes.auth_routes.get_setup_state")
    def test_first_time_setup_rejects_orphaned_non_admin_users(self, mock_get_setup_state, mock_create_user):
        mock_get_setup_state.return_value = {"total_users": 2, "admin_users": 0}

        response = self.client.post("/api/first-time-setup", json={
            "username": "admin",
            "password": "password123",
            "email": "admin@example.com",
            "name": "Admin",
        })

        self.assertEqual(response.status_code, 409)
        mock_create_user.assert_not_called()

    @patch("routes.auth_routes.retrieve_user")
    def test_signup_rejects_mismatched_password_confirmation(self, mock_retrieve_user):
        mock_retrieve_user.return_value = None

        response = self.client.post("/api/create_user", json={
            "username": "user",
            "password": "password123",
            "confirmPassword": "password456",
            "email": "user@example.com",
            "name": "User",
        })

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.get_json()["error"], "Passwords do not match")

    def test_first_time_setup_rejects_mismatched_password_confirmation(self):
        response = self.client.post("/api/first-time-setup", json={
            "username": "admin",
            "password": "password123",
            "confirmPassword": "password456",
            "email": "admin@example.com",
            "name": "Admin",
        })

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.get_json()["error"], "Passwords do not match")


if __name__ == "__main__":
    unittest.main()
