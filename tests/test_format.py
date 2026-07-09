"""Tests for format.py normalization functions."""
import unittest
import hashlib
import sys
import os
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from format import (
    make_article_id,
    clean_html,
    extract_article_content,
    extract_images,
    first_img,
    make_preview,
    split_into_paragraphs,
    has_good_content,
    fetch_full_article,
)


class TestMakeArticleId(unittest.TestCase):
    def test_returns_sha256_of_url(self):
        url = "https://example.com/article"
        expected = hashlib.sha256(url.encode("utf-8")).hexdigest()
        self.assertEqual(make_article_id(url), expected)

    def test_different_urls_different_ids(self):
        id1 = make_article_id("https://example.com/a")
        id2 = make_article_id("https://example.com/b")
        self.assertNotEqual(id1, id2)

    def test_same_url_same_id(self):
        id1 = make_article_id("https://example.com/a")
        id2 = make_article_id("https://example.com/a")
        self.assertEqual(id1, id2)


class TestHasGoodContent(unittest.TestCase):
    def test_empty_text_returns_false(self):
        self.assertFalse(has_good_content(""))

    def test_none_returns_false(self):
        self.assertFalse(has_good_content(None))

    def test_short_text_returns_false(self):
        self.assertFalse(has_good_content("short"))

    def test_long_text_returns_true(self):
        text = "x" * 1200
        self.assertTrue(has_good_content(text))

    def test_exactly_min_length_returns_true(self):
        text = "x" * 1200
        self.assertTrue(has_good_content(text))


class TestCleanHtml(unittest.TestCase):
    def test_empty_returns_empty(self):
        self.assertEqual(clean_html(""), "")

    def test_none_returns_empty(self):
        self.assertEqual(clean_html(None), "")

    def test_plain_text_unchanged(self):
        self.assertEqual(clean_html("Hello world"), "Hello world")

    def test_strips_html_tags(self):
        result = clean_html("<p>Hello <b>world</b></p>")
        self.assertEqual(result, "Hello world")

    def test_removes_script_tags(self):
        result = clean_html("<p>Hello</p><script>alert('xss')</script>")
        self.assertEqual(result, "Hello")

    def test_removes_style_tags(self):
        result = clean_html("<p>Text</p><style>body{color:red}</style>")
        self.assertEqual(result, "Text")


class TestFirstImg(unittest.TestCase):
    def test_empty_returns_none(self):
        self.assertIsNone(first_img(""))

    def test_none_returns_none(self):
        self.assertIsNone(first_img(None))

    def test_finds_img_src(self):
        html = '<div><img src="https://example.com/img.jpg"></div>'
        self.assertEqual(first_img(html), "https://example.com/img.jpg")

    def test_finds_data_src(self):
        html = '<div><img data-src="https://example.com/img.jpg"></div>'
        self.assertEqual(first_img(html), "https://example.com/img.jpg")

    def test_no_img_returns_none(self):
        html = "<p>No image here</p>"
        self.assertIsNone(first_img(html))

    def test_prefers_src_over_data_src(self):
        html = '<img src="https://example.com/src.jpg" data-src="https://example.com/data.jpg">'
        self.assertEqual(first_img(html), "https://example.com/src.jpg")

    def test_finds_lazy_loaded_image(self):
        html = '<img data-lazy-src="/lazy.jpg">'
        self.assertEqual(first_img(html, base_url="https://example.com/story"), "https://example.com/lazy.jpg")


class TestExtractImages(unittest.TestCase):
    def test_extracts_lazy_and_srcset_images(self):
        html = """
        <picture>
          <source data-srcset="/one.jpg 1x, /two.jpg 2x">
          <img data-original="/fallback.jpg">
        </picture>
        """

        self.assertEqual(
            extract_images(html, base_url="https://example.com/news/story"),
            [
                "https://example.com/fallback.jpg",
                "https://example.com/one.jpg",
                "https://example.com/two.jpg",
            ],
        )


class TestExtractArticleContent(unittest.TestCase):
    @patch("format.trafilatura.extract", return_value=None)
    def test_falls_back_to_basic_web_scraping_when_trafilatura_misses(self, mock_extract):
        html = """
        <html><body>
          <nav>Navigation should not win.</nav>
          <article>
            <p>This fallback paragraph is intentionally long enough to be useful for extraction.</p>
            <p>It should be returned even when the primary extractor is unable to find content.</p>
          </article>
        </body></html>
        """

        result = extract_article_content(html)

        self.assertIn("fallback paragraph", result["text"])
        self.assertIn("<p>This fallback paragraph", result["html"])
        self.assertEqual(result["extractor"], "beautifulsoup_fallback")

    @patch("format.trafilatura.extract", return_value=None)
    def test_fallback_scores_article_container_over_noisy_body(self, mock_extract):
        html = """
        <html><body>
          <div class="menu">
            <a>Market</a><a>World</a><a>Business</a><a>Technology</a>
            <p>This navigation copy is deliberately long enough that raw body length alone would be misleading.</p>
          </div>
          <section data-testid="article-body">
            <h1>Useful headline</h1>
            <p>This is the actual article paragraph with enough substance to be extracted by the generic scraper.</p>
            <p>This second article paragraph should also appear in the parsed fallback text.</p>
          </section>
          <div class="related">
            <p>Related links and promotional modules should not dominate extraction.</p>
          </div>
        </body></html>
        """

        result = extract_article_content(html)

        self.assertIn("actual article paragraph", result["text"])
        self.assertIn("second article paragraph", result["text"])
        self.assertNotIn("Navigation copy", result["text"])
        self.assertEqual(result["extractor"], "beautifulsoup_fallback")

    @patch("format.trafilatura.extract", return_value=None)
    def test_extracts_article_body_from_generic_json_script(self, mock_extract):
        html = """
        <html><head>
          <script type="application/json">
            {
              "props": {
                "pageProps": {
                  "story": {
                    "articleBody": [
                      "The first JSON paragraph has enough article text to be useful.",
                      "The second JSON paragraph should be preserved as body content too."
                    ]
                  }
                }
              }
            }
          </script>
        </head><body><div>Shell content only.</div></body></html>
        """

        result = extract_article_content(html)

        self.assertIn("first JSON paragraph", result["text"])
        self.assertIn("second JSON paragraph", result["text"])
        self.assertIn("<p>The first JSON paragraph", result["html"])
        self.assertEqual(result["extractor"], "json_script_fallback")


class TestMakePreview(unittest.TestCase):
    def test_empty_returns_empty(self):
        self.assertEqual(make_preview(""), "")

    def test_none_returns_empty(self):
        self.assertEqual(make_preview(None), "")

    def test_short_text_unchanged(self):
        self.assertEqual(make_preview("Hello world"), "Hello world")

    def test_long_text_truncated(self):
        text = "word " * 200
        result = make_preview(text)
        self.assertLessEqual(len(result), 310)
        self.assertTrue(result.endswith("..."))

    def test_exact_limit_stays(self):
        text = "a" * 300
        self.assertEqual(make_preview(text), text)


class TestSplitIntoParagraphs(unittest.TestCase):
    def test_empty_returns_empty_list(self):
        self.assertEqual(split_into_paragraphs(""), [])

    def test_none_returns_empty_list(self):
        self.assertEqual(split_into_paragraphs(None), [])

    def test_splits_by_newlines(self):
        text = "This is a very long first paragraph that should definitely be long enough to pass the forty character minimum filter.\n\nThis is another very long second paragraph that should also be long enough to pass the forty character minimum filter for sure."
        result = split_into_paragraphs(text)
        self.assertGreaterEqual(len(result), 2)

    def test_small_sentences_are_grouped(self):
        text = "Short. Sentences. Here. And. More."
        result = split_into_paragraphs(text)
        self.assertGreater(len(result), 0)


if __name__ == "__main__":
    unittest.main()
