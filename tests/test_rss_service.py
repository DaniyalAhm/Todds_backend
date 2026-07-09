"""Tests for direct RSS/Atom feed parsing."""
import os
import sys
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from services.rss_service import (
    article_from_parts,
    child_html,
    discover_feed_url,
    feed_headers,
    fetch_feed_content,
    fetch_articles_from_feeds,
    media_images,
    media_thumbnail,
    parse_feed,
)


RSS_FIXTURE = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/">
  <channel>
    <title>Example RSS</title>
    <link>https://example.com</link>
    <description>Example RSS feed description</description>
    <item>
      <title>RSS Article</title>
      <link>https://example.com/rss-article</link>
      <guid>rss-guid-1</guid>
      <author>writer@example.com</author>
      <category>News</category>
      <pubDate>Mon, 15 Jan 2024 10:00:00 GMT</pubDate>
      <description><![CDATA[<p>Short summary text for the RSS item.</p>]]></description>
      <content:encoded><![CDATA[<p>This is article content from RSS.</p>]]></content:encoded>
    </item>
  </channel>
</rss>
"""


ATOM_FIXTURE = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <title>Example Atom</title>
  <subtitle>Example Atom feed description</subtitle>
  <link rel="alternate" href="https://example.com" />
  <entry>
    <title>Atom Article</title>
    <id>atom-guid-1</id>
    <author><name>Atom Writer</name></author>
    <category term="Technology" />
    <link rel="alternate" href="https://example.com/atom-article" />
    <updated>2024-01-15T10:00:00Z</updated>
    <summary><![CDATA[<p>Atom summary text.</p>]]></summary>
  </entry>
</feed>
"""


GUARDIAN_RSS_FIXTURE = """<?xml version="1.0" encoding="UTF-8"?>
<rss xmlns:media="http://search.yahoo.com/mrss/" version="2.0">
  <channel>
    <title>The Guardian</title>
    <link>https://www.theguardian.com/world</link>
    <description>World news</description>
    <item>
      <title>Test article from Guardian</title>
      <link>https://www.theguardian.com/test-article</link>
      <description>&lt;p&gt;Test summary with no images.&lt;/p&gt;</description>
      <guid>https://www.theguardian.com/test-article</guid>
      <pubDate>Mon, 07 Jul 2025 10:00:00 GMT</pubDate>
      <media:content width="140" url="https://i.guim.co.uk/img/test/thumb.jpg?width=140&amp;s=abc123" />
      <media:content width="460" url="https://i.guim.co.uk/img/test/thumb.jpg?width=460&amp;s=def456" />
      <media:content width="700" url="https://i.guim.co.uk/img/test/thumb.jpg?width=700&amp;s=ghi789" />
    </item>
    <item>
      <title>Second Guardian article</title>
      <link>https://www.theguardian.com/second-article</link>
      <description>&lt;p&gt;Second test.&lt;/p&gt;</description>
      <guid>https://www.theguardian.com/second-article</guid>
      <pubDate>Mon, 06 Jul 2025 10:00:00 GMT</pubDate>
      <media:content width="140" url="https://i.guim.co.uk/img/test/second.jpg?width=140&amp;s=abc" />
      <media:content width="700" url="https://i.guim.co.uk/img/test/second.jpg?width=700&amp;s=def" />
    </item>
  </channel>
</rss>
"""


class TestRssService(unittest.TestCase):
    def test_discovers_feed_url_from_html(self):
        html = '<html><head><link rel="alternate" type="application/rss+xml" href="/feed.xml"></head></html>'
        self.assertEqual(discover_feed_url("https://example.com/news", html), "https://example.com/feed.xml")

    @patch("services.rss_parser.fetch_full_article", return_value={"text": "", "html": "", "status_code": 0, "error": None})
    @patch("services.rss_service.fetch_feed_content")
    def test_parses_rss_feed(self, mock_fetch, mock_full_article):
        mock_fetch.return_value.content = RSS_FIXTURE
        mock_fetch.return_value.url = "https://example.com/feed.xml"
        mock_fetch.return_value.ok = True

        articles = parse_feed("https://example.com/feed.xml", feed_categories=["Politics"])

        self.assertEqual(len(articles), 1)
        self.assertEqual(articles[0]["title"], "RSS Article")
        self.assertEqual(articles[0]["url"], "https://example.com/rss-article")
        self.assertEqual(articles[0]["source"], "Example RSS")
        self.assertEqual(articles[0]["feed_url"], "https://example.com/feed.xml")
        self.assertEqual(articles[0]["feed_title"], "Example RSS")
        self.assertEqual(articles[0]["author"], "writer@example.com")
        self.assertEqual(articles[0]["guid"], "rss-guid-1")
        self.assertEqual(articles[0]["metadata"]["categories"], ["News"])
        self.assertEqual(articles[0]["metadata"]["feed_categories"], ["Politics"])
        self.assertEqual(articles[0]["metadata"]["feed_site_url"], "https://example.com")
        self.assertEqual(articles[0]["metadata"]["source_format"], "rss")

    @patch("services.rss_parser.fetch_full_article", return_value={"text": "", "html": "", "status_code": 0, "error": None})
    @patch("services.rss_service.fetch_feed_content")
    def test_parses_atom_feed(self, mock_fetch, mock_full_article):
        mock_fetch.return_value.content = ATOM_FIXTURE
        mock_fetch.return_value.url = "https://example.com/feed.atom"
        mock_fetch.return_value.ok = True

        articles = parse_feed("https://example.com/feed.atom", feed_categories=["Tech"])

        self.assertEqual(len(articles), 1)
        self.assertEqual(articles[0]["title"], "Atom Article")
        self.assertEqual(articles[0]["url"], "https://example.com/atom-article")
        self.assertEqual(articles[0]["source"], "Example Atom")
        self.assertEqual(articles[0]["feed_url"], "https://example.com/feed.atom")
        self.assertEqual(articles[0]["author"], "Atom Writer")
        self.assertEqual(articles[0]["guid"], "atom-guid-1")
        self.assertEqual(articles[0]["metadata"]["categories"], ["Technology"])
        self.assertEqual(articles[0]["metadata"]["feed_categories"], ["Tech"])
        self.assertEqual(articles[0]["metadata"]["source_format"], "atom")

    @patch("services.rss_fetcher.HTTP_SESSION.get")
    def test_fetch_discovers_feed_from_html_page(self, mock_get):
        html_response = MagicMock()
        html_response.headers = {"content-type": "text/html"}
        html_response.text = '<link rel="alternate" type="application/rss+xml" href="/rss.xml">'
        html_response.raise_for_status.return_value = None

        feed_response = MagicMock()
        feed_response.headers = {"content-type": "application/rss+xml"}
        feed_response.text = RSS_FIXTURE
        feed_response.raise_for_status.return_value = None

        mock_get.side_effect = [html_response, feed_response]

        result = fetch_feed_content("https://example.com/news")

        self.assertEqual(result.content, RSS_FIXTURE)
        self.assertEqual(result.url, "https://example.com/rss.xml")
        self.assertEqual(mock_get.call_count, 2)

    def test_feed_headers_use_browser_user_agent_and_referer(self):
        headers = feed_headers("https://example.com/feed.xml")

        self.assertIn("Mozilla/5.0", headers["User-Agent"])
        self.assertEqual(headers["Referer"], "https://example.com/")
        self.assertIn("application/rss+xml", headers["Accept"])

    @patch("services.rss_fetcher.HTTP_SESSION.get")
    def test_fetch_retries_401_with_alternate_headers(self, mock_get):
        unauthorized = MagicMock()
        unauthorized.status_code = 401
        unauthorized.headers = {"content-type": "text/plain"}
        unauthorized.text = "Unauthorized"
        unauthorized.raise_for_status.side_effect = AssertionError("should retry before raising")

        feed_response = MagicMock()
        feed_response.status_code = 200
        feed_response.headers = {"content-type": "application/rss+xml"}
        feed_response.text = RSS_FIXTURE
        feed_response.raise_for_status.return_value = None

        mock_get.side_effect = [unauthorized, feed_response]

        result = fetch_feed_content("https://example.com/feed.xml")

        self.assertEqual(result.content, RSS_FIXTURE)
        self.assertEqual(mock_get.call_count, 2)
        first_headers = mock_get.call_args_list[0].kwargs["headers"]
        second_headers = mock_get.call_args_list[1].kwargs["headers"]
        self.assertIn("Mozilla/5.0", first_headers["User-Agent"])
        self.assertEqual(second_headers["User-Agent"], "Todds-Deck/1.0")

    @patch("services.rss_service.parse_feed")
    def test_fetch_articles_from_feeds_sorts_newest_first(self, mock_parse):
        mock_parse.side_effect = [
            [{"title": "Older", "published": 1}],
            [{"title": "Newer", "published": 2}],
        ]

        articles = fetch_articles_from_feeds([
            {"title": "One", "url": "https://example.com/one.xml"},
            {"title": "Two", "url": "https://example.com/two.xml"},
        ])

        self.assertEqual([article["title"] for article in articles], ["Newer", "Older"])

    def test_media_images_extracts_from_media_content_without_type(self):
        from xml.etree import ElementTree
        root = ElementTree.fromstring(GUARDIAN_RSS_FIXTURE.encode("utf-8"))
        item = root.find("channel").findall("item")[0]

        imgs = media_images(item)
        self.assertEqual(len(imgs), 3)
        self.assertTrue(imgs[0].startswith("https://i.guim.co.uk/img/test/thumb.jpg"))
        self.assertIn("width=140", imgs[0])
        self.assertIn("width=460", imgs[1])
        self.assertIn("width=700", imgs[2])

    def test_media_thumbnail_picks_first_media_content(self):
        from xml.etree import ElementTree
        root = ElementTree.fromstring(GUARDIAN_RSS_FIXTURE.encode("utf-8"))
        item = root.find("channel").findall("item")[0]

        thumb = media_thumbnail(item)
        self.assertIsNotNone(thumb)
        self.assertIn("width=140", thumb)

    @patch("services.rss_parser.fetch_full_article", return_value={"text": "", "html": "", "status_code": 0, "error": None})
    @patch("services.rss_service.fetch_feed_content")
    def test_guardian_feed_articles_have_photos(self, mock_fetch, mock_full_article):
        mock_fetch.return_value.content = GUARDIAN_RSS_FIXTURE
        mock_fetch.return_value.url = "https://www.theguardian.com/world/rss"
        mock_fetch.return_value.ok = True

        articles = parse_feed("https://www.theguardian.com/world/rss")
        self.assertEqual(len(articles), 2)

        for a in articles:
            self.assertGreater(len(a["photos"]), 0, f"{a['title']} should have photos")
            self.assertIsNotNone(a["thumbnail"], f"{a['title']} should have a thumbnail")

        self.assertEqual(len(articles[0]["photos"]), 3)
        self.assertEqual(len(articles[1]["photos"]), 2)

    def test_child_html_keeps_inner_markup_without_namespaced_wrapper(self):
        from xml.etree import ElementTree

        root = ElementTree.fromstring(
            """<item xmlns:content="http://purl.org/rss/1.0/modules/content/">
              <content:encoded><![CDATA[<p>Body <strong>text</strong>.</p>]]></content:encoded>
            </item>"""
        )

        self.assertEqual(child_html(root, "encoded"), "<p>Body <strong>text</strong>.</p>")

    @patch("services.rss_parser.fetch_full_article")
    def test_scraped_metadata_supplies_canonical_author_date_and_image(self, mock_full_article):
        mock_full_article.return_value = {
            "text": "Scraped article text that is long enough to beat the short feed summary.",
            "html": "<p>Scraped article text that is long enough to beat the short feed summary.</p>",
            "raw_html": """
              <html><head>
                <link rel="canonical" href="https://example.com/canonical" />
                <meta name="author" content="Scraped Author" />
                <meta property="article:published_time" content="2024-01-15T10:00:00Z" />
                <meta property="og:image" content="/hero.jpg" />
              </head><body></body></html>
            """,
            "status_code": 200,
            "extractor": "beautifulsoup_fallback",
            "error": None,
        }

        article = article_from_parts(
            title="Feed Title",
            link="https://example.com/tracked?utm=1",
            source="Example",
            feed_url="https://example.com/feed.xml",
            feed_title="Example",
            published=None,
            raw_content="Short",
        )

        self.assertEqual(article["url"], "https://example.com/canonical")
        self.assertEqual(article["author"], "Scraped Author")
        self.assertEqual(article["published"], 1705312800)
        self.assertEqual(article["thumbnail"], "https://example.com/hero.jpg")
        self.assertEqual(article["metadata"]["content_extractor"], "beautifulsoup_fallback")


if __name__ == "__main__":
    unittest.main()
