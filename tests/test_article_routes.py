"""Tests for article_routes.py sync and parsing cache logic."""
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from routes.article_routes import enrich_articles_after_ingest, existing_parse_is_complete, sync_articles_from_feeds


class TestSyncArticlesFromFeeds(unittest.TestCase):
    @patch("routes.article_routes.parse_article")
    @patch("routes.article_routes.save_article")
    @patch("routes.article_routes.enrich_articles_after_ingest")
    @patch("routes.article_routes.fetch_articles_from_feeds")
    @patch("routes.article_routes.get_all_feed_sources")
    def test_sync_fetches_and_saves(self, mock_get_feeds, mock_rss_fetch, mock_enrich, mock_save, mock_parse):
        mock_get_feeds.return_value = [
            {"title": "RSS Feed", "url": "https://example.com/rss", "type": "rss"},
        ]
        mock_rss_fetch.return_value = [
            {"id": "rss-1", "title": "RSS Old", "published": 100, "url": "https://example.com/old", "feed_url": "https://example.com/rss", "content_status": "summary_only"},
            {"id": "rss-2", "title": "RSS Medium", "published": 200, "url": "https://example.com/medium", "feed_url": "https://example.com/rss", "content_status": "summary_only"},
        ]
        mock_parse.side_effect = [
            {"title": "Parsed Medium", "url": "https://example.com/medium", "content_status": "full", "content": ["medium"], "summary": "medium summary", "metadata": {"content_html": "<p>medium</p>"}},
            {"title": "Parsed Old", "url": "https://example.com/old", "content_status": "full", "content": ["old"], "summary": "old summary", "metadata": {"content_html": "<p>old</p>"}},
        ]
        mock_save.return_value = None
        mock_enrich.return_value = {"enriched_count": 1, "enrich_failed_count": 0}

        result = sync_articles_from_feeds()

        self.assertEqual(result["feeds_checked"], 1)
        self.assertEqual(result["entries_found"], 2)
        self.assertEqual(result["saved_count"], 2)
        self.assertEqual(result["parse_failed_count"], 0)
        self.assertEqual(result["enriched_count"], 1)
        saved_calls = [call[0][0] for call in mock_save.call_args_list]
        saved_titles = [a["title"] for a in saved_calls]
        self.assertEqual(saved_titles, ["Parsed Medium", "Parsed Old"])

    @patch("routes.article_routes.parse_article")
    @patch("routes.article_routes.save_article")
    @patch("routes.article_routes.enrich_articles_after_ingest")
    @patch("routes.article_routes.fetch_articles_from_feeds")
    @patch("routes.article_routes.get_all_feed_sources")
    def test_sync_handles_empty_feeds(self, mock_get_feeds, mock_rss_fetch, mock_enrich, mock_save, mock_parse):
        mock_get_feeds.return_value = []

        result = sync_articles_from_feeds()

        self.assertEqual(result["message"], "No feeds found")
        self.assertEqual(result["saved_count"], 0)
        self.assertEqual(result["feeds_checked"], 0)
        mock_rss_fetch.assert_not_called()
        mock_enrich.assert_not_called()
        mock_save.assert_not_called()
        mock_parse.assert_not_called()

    @patch("routes.article_routes.parse_article")
    @patch("routes.article_routes.save_article")
    @patch("routes.article_routes.enrich_articles_after_ingest")
    @patch("routes.article_routes.fetch_articles_from_feeds")
    @patch("routes.article_routes.get_all_feed_sources")
    def test_save_continues_on_individual_failure(self, mock_get_feeds, mock_rss_fetch, mock_enrich, mock_save, mock_parse):
        mock_get_feeds.return_value = [
            {"title": "RSS Feed", "url": "https://example.com/rss", "type": "rss"},
        ]
        mock_rss_fetch.return_value = [
            {"id": "good", "title": "Good Article", "published": 100, "url": "https://example.com/good", "content_status": "summary_only"},
            {"id": "bad", "title": "Bad Article", "published": 200, "url": "https://example.com/bad", "content_status": "summary_only"},
        ]
        mock_parse.side_effect = [
            {"title": "Parsed Good", "url": "https://example.com/good", "content_status": "full", "content": ["good"], "summary": "good summary", "metadata": {"content_html": "<p>good</p>"}},
            {"content_status": "failed", "error": "Could not download article"},
        ]

        def save_side_effect(article):
            if article["title"] == "Parsed Good":
                raise Exception("DB error")

        mock_save.side_effect = save_side_effect
        mock_enrich.return_value = {"enriched_count": 0, "enrich_failed_count": 1}

        result = sync_articles_from_feeds()

        self.assertEqual(result["saved_count"], 0)
        self.assertEqual(result["entries_found"], 2)
        self.assertEqual(result["parse_failed_count"], 1)


class TestEnrichArticlesAfterIngest(unittest.TestCase):
    @patch("routes.article_routes.save_article")
    @patch("routes.article_routes.parse_article")
    def test_enriches_summary_only_articles(self, mock_parse, mock_save):
        mock_parse.return_value = {
            "title": "Parsed Title",
            "url": "https://example.com/article",
            "source": "Example",
            "author": "Author",
            "published": 123,
            "thumbnail": "https://example.com/thumb.jpg",
            "photos": ["https://example.com/thumb.jpg"],
            "content_status": "full",
            "content_text": "Parsed body text",
            "content_html": "<p>Parsed body text</p>",
            "metadata": {"content_extractor": "test"},
        }

        result = enrich_articles_after_ingest([
            {
                "id": "a1",
                "title": "Feed Title",
                "url": "https://example.com/article",
                "source": "Feed Source",
                "content_status": "summary_only",
                "metadata": {"source_format": "miniflux"},
            }
        ], limit=5)

        self.assertEqual(result["enriched_count"], 1)
        saved_article = mock_save.call_args[0][0]
        self.assertEqual(saved_article["content_status"], "full")
        self.assertEqual(saved_article["metadata"]["content_text"], "Parsed body text")

    @patch("routes.article_routes.save_article")
    @patch("routes.article_routes.parse_article")
    def test_skips_failed_parse_results(self, mock_parse, mock_save):
        mock_parse.return_value = {
            "content_status": "failed",
            "error": "Could not download article",
        }

        result = enrich_articles_after_ingest([
            {
                "id": "a1",
                "title": "Feed Title",
                "url": "https://example.com/article",
                "content_status": "summary_only",
                "metadata": {},
            }
        ], limit=5)

        self.assertEqual(result["enriched_count"], 0)
        self.assertEqual(result["enrich_failed_count"], 1)
        mock_save.assert_not_called()


class TestExistingParseComplete(unittest.TestCase):
    def test_empty_full_record_is_not_complete(self):
        article = {
            "title": "Old cached title",
            "content_status": "full",
            "content": [],
            "metadata": {},
        }

        self.assertFalse(existing_parse_is_complete(article))

    def test_record_with_content_and_metadata_is_complete(self):
        article = {
            "title": "Parsed title",
            "source": "Example",
            "content_status": "full",
            "content": ["A parsed paragraph with useful text."],
            "metadata": {"content_html": "<p>A parsed paragraph with useful text.</p>"},
        }

        self.assertTrue(existing_parse_is_complete(article))


if __name__ == "__main__":
    unittest.main()
