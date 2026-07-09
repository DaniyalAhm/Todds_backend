"""Tests for per-feed request limits in rss_service."""
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from services.rss_service import _parse_single_feed


class TestPerFeedRequestLimit(unittest.TestCase):
    @patch("services.rss_service.miniflux_enabled")
    @patch("services.rss_service.parse_feed")
    def test_parse_single_feed_uses_feed_request_limit(self, mock_parse_feed, mock_miniflux_enabled):
        mock_miniflux_enabled.return_value = False
        mock_parse_feed.return_value = []

        _parse_single_feed({
            "url": "https://example.com/rss",
            "title": "Example",
            "request_limit": 17,
        }, 50)

        self.assertEqual(mock_parse_feed.call_args.kwargs["limit"], 17)

    @patch("services.rss_service.miniflux_enabled")
    @patch("services.rss_service.fetch_articles_for_feed")
    def test_parse_single_feed_caps_feed_request_limit(self, mock_fetch_articles_for_feed, mock_miniflux_enabled):
        mock_miniflux_enabled.return_value = True
        mock_fetch_articles_for_feed.return_value = []

        _parse_single_feed({
            "url": "https://example.com/rss",
            "title": "Example",
            "source_kind": "direct",
            "request_limit": 500,
        }, 50)

        self.assertEqual(mock_fetch_articles_for_feed.call_args.kwargs["limit"], 200)


if __name__ == "__main__":
    unittest.main()
