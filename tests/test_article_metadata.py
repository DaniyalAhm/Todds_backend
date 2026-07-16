"""Tests for normalized article metadata extraction and merging."""
import hashlib
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from services.article_metadata import (
    extract_page_metadata,
    merge_articles,
    normalized_article,
    parse_datetime,
)


HTML_FIXTURE = """
<!doctype html>
<html lang="en">
  <head>
    <link rel="canonical" href="/canonical-story" />
    <meta property="og:title" content="Canonical Story" />
    <meta property="og:description" content="A useful description." />
    <meta property="og:site_name" content="Example News" />
    <meta property="og:image" content="/image.jpg" />
    <meta property="article:published_time" content="2024-01-15T10:00:00Z" />
    <meta property="article:modified_time" content="2024-01-16T10:00:00Z" />
    <meta name="keywords" content="Politics, Policy" />
    <script type="application/ld+json">
      {
        "@type": "NewsArticle",
        "headline": "JSON-LD Story",
        "author": {"name": "Jane Reporter"},
        "publisher": {"name": "JSON Publisher"},
        "datePublished": "2024-01-14T09:00:00Z"
      }
    </script>
  </head>
  <body><h1>Fallback title</h1></body>
</html>
"""


class TestArticleMetadata(unittest.TestCase):
    def test_extracts_normalized_page_metadata(self):
        metadata = extract_page_metadata("https://example.com/input?utm=1", HTML_FIXTURE)

        self.assertEqual(metadata["canonical_url"], "https://example.com/canonical-story")
        self.assertEqual(metadata["title"], "JSON-LD Story")
        self.assertEqual(metadata["author"], "Jane Reporter")
        self.assertEqual(metadata["site_name"], "JSON Publisher")
        self.assertEqual(metadata["published"], 1705222800)
        self.assertEqual(metadata["modified"], 1705399200)
        self.assertEqual(metadata["image"], "https://example.com/image.jpg")
        self.assertEqual(metadata["categories"], ["Politics", "Policy"])

    def test_extracts_article_metadata_from_generic_application_json(self):
        html = """
        <html><head>
          <script type="application/json">
            {
              "props": {
                "pageProps": {
                  "article": {
                    "@type": "NewsArticle",
                    "headline": "Embedded JSON Headline",
                    "description": "Embedded description",
                    "datePublished": "2024-02-01T12:30:00Z",
                    "dateModified": "2024-02-01T13:30:00Z",
                    "author": [{"name": "JSON Author"}],
                    "publisher": {"name": "JSON Publisher"},
                    "image": {"url": "/json-image.jpg"},
                    "keywords": ["Markets", "Companies"],
                    "articleSection": "Business"
                  }
                }
              }
            }
          </script>
        </head><body></body></html>
        """

        metadata = extract_page_metadata("https://example.com/story", html)

        self.assertEqual(metadata["title"], "Embedded JSON Headline")
        self.assertEqual(metadata["description"], "Embedded description")
        self.assertEqual(metadata["author"], "JSON Author")
        self.assertEqual(metadata["site_name"], "JSON Publisher")
        self.assertEqual(metadata["published"], 1706790600)
        self.assertEqual(metadata["modified"], 1706794200)
        self.assertEqual(metadata["image"], "https://example.com/json-image.jpg")
        self.assertEqual(metadata["categories"], ["Markets", "Companies"])
        self.assertEqual(metadata["section"], "Business")

    def test_extracts_multiple_standard_tag_meta_values(self):
        html = """
        <html><head>
          <meta property="article:tag" content="Markets" />
          <meta property="article:tag" content="Policy" />
          <meta name="parsely-tags" content="Markets, Economy" />
        </head></html>
        """

        metadata = extract_page_metadata("https://example.com/story", html)

        self.assertEqual(metadata["categories"], ["Markets", "Policy", "Economy"])

    def test_normalized_article_uses_canonical_id_and_typed_published(self):
        article = normalized_article(
            url="https://example.com/input?utm=1",
            title="Canonical Story",
            published=parse_datetime("Mon, 15 Jan 2024 10:00:00 GMT"),
            content_text="This is a long enough sentence to become one stored paragraph.",
            metadata={"canonical_url": "https://example.com/canonical-story"},
        )

        expected_id = hashlib.sha256("https://example.com/canonical-story".encode("utf-8")).hexdigest()
        self.assertEqual(article["id"], expected_id)
        self.assertEqual(article["url"], "https://example.com/canonical-story")
        self.assertEqual(article["date"], 1705312800)
        self.assertEqual(article["published"], 1705312800)
        self.assertEqual(article["metadata"]["content_length"], 62)

    def test_merge_preserves_existing_metadata_when_incoming_is_empty(self):
        existing = {
            "id": "a",
            "title": "Old",
            "url": "https://example.com/a",
            "photos": ["one.jpg"],
            "content": ["Existing content"],
            "metadata": {"description": "Existing", "content_html": "<p>Existing</p>"},
        }
        incoming = {
            "id": "a",
            "title": "New",
            "url": "https://example.com/a",
            "photos": ["one.jpg", "two.jpg"],
            "content": [],
            "metadata": {"description": "", "content_html": ""},
        }

        merged = merge_articles(existing, incoming)

        self.assertEqual(merged["title"], "New")
        self.assertEqual(merged["photos"], ["one.jpg", "two.jpg"])
        self.assertEqual(merged["content"], ["Existing content"])
        self.assertEqual(merged["metadata"]["description"], "Existing")
        self.assertEqual(merged["metadata"]["content_html"], "<p>Existing</p>")


if __name__ == "__main__":
    unittest.main()
