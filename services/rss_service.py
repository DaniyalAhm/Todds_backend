from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Dict, List, Optional
from xml.etree import ElementTree

from services.rss_fetcher import FeedFetchResult, discover_feed_url, feed_headers, fetch_feed_content, get_with_feed_headers, rss_debug
from config import settings
from services.miniflux_service import fetch_articles_for_feed, miniflux_enabled
from services.rss_parser import (
    article_from_parts,
    child_html,
    media_images,
    media_thumbnail,
    parse_atom,
    parse_rss,
)


def parse_feed(feed_url: str, feed_title: str = "", feed_categories: Optional[List[str]] = None, limit: int = 50) -> List[Dict]:
    fetch_result = fetch_feed_content(feed_url)
    if not fetch_result.ok:
        rss_debug(f"Skipping {feed_url}: {fetch_result.error}", "failure")
        return []

    resolved_url = fetch_result.url or feed_url
    feed_categories = feed_categories or []
    try:
        root = ElementTree.fromstring(fetch_result.content.encode("utf-8"))
    except ElementTree.ParseError as exc:
        rss_debug(f"Could not parse XML from {resolved_url}: {exc}", "failure")
        return []

    root_name = root.tag.rsplit("}", 1)[-1].lower()
    if root_name in {"rss", "rdf"}:
        articles = parse_rss(root, resolved_url, feed_title, feed_categories, limit)
    elif root_name == "feed":
        articles = parse_atom(root, resolved_url, feed_title, feed_categories, limit)
    else:
        rss_debug(f"Unsupported feed root {root_name} for {resolved_url}", "failure")
        return []

    if articles:
        rss_debug(f"Parsed {len(articles)} articles from {resolved_url}", "success")
    else:
        rss_debug(f"Parsed no articles from {resolved_url}", "empty")
    return articles


def _effective_limit(feed: Dict, fallback_limit: int) -> int:
    feed_limit = feed.get("request_limit")
    if feed_limit is None:
        return fallback_limit
    try:
        return max(1, min(int(feed_limit), 200))
    except (TypeError, ValueError):
        return fallback_limit


def _parse_single_feed(feed: Dict, limit_per_feed: int) -> List[Dict]:
    feed_url = feed.get("url")
    if not feed_url:
        return []
    effective_limit = _effective_limit(feed, limit_per_feed)
    if miniflux_enabled():
        miniflux_feed_id = feed.get("miniflux_feed_id")
        if miniflux_feed_id or feed.get("source_kind") in {"direct", "rsshub"}:
            try:
                return fetch_articles_for_feed(feed, limit=effective_limit)
            except Exception as exc:
                rss_debug(f"Miniflux fetch failed for {feed_url}: {exc}", "failure")
    return parse_feed(
        feed_url,
        feed.get("title", ""),
        feed_categories=feed.get("categories", []),
        limit=effective_limit,
    )


def fetch_articles_from_feeds(feeds: List[Dict], limit_per_feed: int = 50) -> List[Dict]:
    if not feeds:
        return []

    articles = []
    max_workers = min(settings.feed_fetch_concurrency, max(1, len(feeds)))
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = [executor.submit(_parse_single_feed, feed, limit_per_feed) for feed in feeds if feed.get("url")]
        for future in as_completed(futures):
            try:
                articles.extend(future.result())
            except Exception as exc:
                rss_debug(f"Feed parsing task failed: {exc}", "failure")

    articles.sort(key=lambda article: article.get("published") or 0, reverse=True)
    return articles


__all__ = [
    "FeedFetchResult",
    "article_from_parts",
    "child_html",
    "discover_feed_url",
    "feed_headers",
    "fetch_articles_from_feeds",
    "fetch_feed_content",
    "get_with_feed_headers",
    "media_images",
    "media_thumbnail",
    "parse_feed",
]
