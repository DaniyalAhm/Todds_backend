"""Tests for default category server-side behavior."""
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from flask import Flask

from routes.user_routes import user_bp
from services.users_service import merge_default_categories, remove_category_db


class TestDefaultCategoryHelpers(unittest.TestCase):
    def test_merge_default_categories_appends_missing_defaults(self):
        merged = merge_default_categories(
            [{"id": "custom", "name": "Custom", "feeds": []}],
            [{"id": "world", "name": "World", "feeds": []}],
        )

        self.assertEqual(
            [category["id"] for category in merged],
            ["custom", "world"],
        )

    @patch("services.users_service.get_default_categories")
    def test_remove_category_rejects_default_categories(self, mock_get_default_categories):
        mock_get_default_categories.return_value = [{"id": "world", "name": "World", "feeds": []}]

        result = remove_category_db(1, "world")

        self.assertEqual(result["error"], "Default categories cannot be removed")


class TestDefaultCategoryRoutes(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.secret_key = "test-secret"
        self.app.register_blueprint(user_bp)
        self.client = self.app.test_client()

    def test_default_categories_requires_auth(self):
        response = self.client.get("/api/admin/default-categories")
        self.assertEqual(response.status_code, 401)

    @patch("routes.user_routes.require_admin")
    @patch("routes.user_routes.get_default_categories")
    def test_get_default_categories_returns_data(self, mock_get_default_categories, mock_require_admin):
        mock_require_admin.return_value = None
        mock_get_default_categories.return_value = [{"id": "world", "name": "World", "feeds": []}]

        with self.client.session_transaction() as session:
            session["user_id"] = 1

        response = self.client.get("/api/admin/default-categories")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["data"][0]["id"], "world")

    @patch("routes.user_routes.require_admin")
    @patch("routes.user_routes.update_default_categories")
    def test_update_default_categories_returns_updated_data(self, mock_update_default_categories, mock_require_admin):
        mock_require_admin.return_value = None
        mock_update_default_categories.return_value = [{"id": "world", "name": "World", "feeds": []}]

        with self.client.session_transaction() as session:
            session["user_id"] = 1

        response = self.client.post("/api/admin/default-categories", json={
            "categories": [{"id": "world", "name": "World", "feeds": []}],
        })

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["data"][0]["name"], "World")


if __name__ == "__main__":
    unittest.main()
