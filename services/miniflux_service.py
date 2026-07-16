import os
import time
from typing import Dict, List, Optional

from format import clean_html, make_article_id, make_preview
from services.article_metadata import normalized_article, parse_datetime
from services.http_client import HTTP_SESSION
from services.rss_fetcher import rss_debug


MINIFLUX_URL = os.getenv("MINIFLUX_URL", "http://miniflux:8080").rstrip("/")
MINIFLUX_USERNAME = os.getenv("MINIFLUX_USERNAME", "")
MINIFLUX_PASSWORD = os.getenv("MINIFLUX_PASSWORD", "")
MINIFLUX_CATEGORY_TITLE = os.getenv("MINIFLUX_CATEGORY_TITLE", "Todd's Deck")


def miniflux_enabled() -> bool:
    return bool(MINIFLUX_URL and MINIFLUX_USERNAME and MINIFLUX_PASSWORD)


def _auth():
    return (MINIFLUX_USERNAME, MINIFLUX_PASSWORD)


def _request(method: str, path: str, *, expected=(200,), **kwargs):
    if not miniflux_enabled():
        raise RuntimeError("Miniflux is not configured")
    response = HTTP_SESSION.request(
        method,
        f"{MINIFLUX_URL}{path}",
        auth=_auth(),
        timeout=30,
        **kwargs,
    )
    if response.status_code not in expected:
        detail = response.text.strip() or response.reason
        raise RuntimeError(f"Miniflux {method} {path} failed with HTTP {response.status_code}: {detail}")
    return response


def _request_optional(method: str, path: str, *, expected=(200,), **kwargs):
    if not miniflux_enabled():
        raise RuntimeError("Miniflux is not configured")
    response = HTTP_SESSION.request(
        method,
        f"{MINIFLUX_URL}{path}",
        auth=_auth(),
        timeout=30,
        **kwargs,
    )
    return response, response.status_code in expected


def ensure_category(title: str = MINIFLUX_CATEGORY_TITLE) -> int:
    response = _request("GET", "/v1/categories")
    for category in response.json():
        if category.get("title") == title:
            return category["id"]
    created = _request("POST", "/v1/categories", expected=(201, 200), json={"title": title}).json()
    return created["id"]


def list_feeds() -> List[Dict]:
    return _request("GET", "/v1/feeds").json()


def find_feed_by_url(feed_url: str) -> Optional[Dict]:
    for feed in list_feeds():
        if feed.get("feed_url") == feed_url:
            return feed
    return None


def discover(url: str) -> List[Dict]:
    response = _request("POST", "/v1/discover", json={"url": url})
    return response.json()


def update_feed(feed_id: int, *, title: str, crawler: bool = False) -> Dict:
    response = _request("PUT", f"/v1/feeds/{feed_id}", expected=(200,), json={"title": title, "crawler": crawler})
    return response.json()


def ensure_feed(feed_url: str, title: str = "", category_id: Optional[int] = None) -> Dict:
    candidate_urls = []
    normalized_url = feed_url.rstrip("/")
    for candidate in (feed_url, normalized_url):
        if candidate and candidate not in candidate_urls:
            candidate_urls.append(candidate)

    existing = None
    for candidate in candidate_urls:
        existing = find_feed_by_url(candidate)
        if existing:
            break
    if existing:
        if existing.get("crawler", True):
            update_feed(existing["id"], title=title or existing.get("title", ""), crawler=False)
            for candidate in candidate_urls:
                existing = find_feed_by_url(candidate) or existing
        return existing

    category_id = category_id or ensure_category()
    payload = {"feed_url": feed_url, "category_id": category_id, "crawler": False}
    if title:
        payload["title"] = title

    last_response = None
    last_detail = ""
    transient_errors = ("fetcher:", "internal_error", "stream error", "timeout", "temporarily unavailable")

    for attempt in range(3):
        response, ok = _request_optional("POST", "/v1/feeds", expected=(201, 200), json=payload)
        last_response = response
        if ok:
            return response.json()

        last_detail = response.text.strip() or response.reason
        lower_detail = last_detail.lower()

        discovered = []
        try:
            discovered = discover(feed_url)
        except RuntimeError:
            pass
        for candidate in discovered:
            candidate_url = (candidate.get("feed_url") or candidate.get("url") or "").strip()
            if not candidate_url:
                continue
            payload["feed_url"] = candidate_url
            if not title and candidate.get("title"):
                payload["title"] = candidate["title"]
            for existing_candidate in (candidate_url, candidate_url.rstrip("/")):
                existing = find_feed_by_url(existing_candidate)
                if existing:
                    if existing.get("crawler", True):
                        update_feed(existing["id"], title=payload.get("title", "") or existing.get("title", ""), crawler=False)
                        for lookup in (existing_candidate, existing_candidate.rstrip("/")):
                            existing = find_feed_by_url(lookup) or existing
                    return existing
            response, ok = _request_optional("POST", "/v1/feeds", expected=(201, 200), json=payload)
            last_response = response
            if ok:
                return response.json()
            last_detail = response.text.strip() or response.reason
            lower_detail = last_detail.lower()

        for lookup in candidate_urls:
            existing = find_feed_by_url(lookup)
            if existing:
                if existing.get("crawler", True):
                    update_feed(existing["id"], title=payload.get("title", "") or existing.get("title", ""), crawler=False)
                    for refreshed in candidate_urls:
                        existing = find_feed_by_url(refreshed) or existing
                return existing

        if not any(token in lower_detail for token in transient_errors):
            break
        time.sleep(1)

    raise RuntimeError(f"Miniflux POST /v1/feeds failed with HTTP {last_response.status_code if last_response else 0}: {last_detail}")


def refresh_feed(feed_id: int) -> None:
    _request("PUT", f"/v1/feeds/{feed_id}/refresh", expected=(204, 200))


def delete_feed(feed_id: int) -> None:
    _request("DELETE", f"/v1/feeds/{feed_id}", expected=(204, 200))


def get_feed_entries(feed_id: int, limit: int = 50) -> List[Dict]:
    response = _request("GET", f"/v1/feeds/{feed_id}/entries?limit={limit}&direction=desc&order=published_at")
    payload = response.json()
    return payload.get("entries", []) if isinstance(payload, dict) else payload


def miniflux_entry_to_article(entry: Dict, feed: Dict, feed_categories: Optional[List[str]] = None) -> Dict:
    content_html = entry.get("content", "") or ""
    content_text = clean_html(content_html)
    published = parse_datetime(entry.get("published_at"))
    feed_title = feed.get("title") or entry.get("feed", {}).get("title") or ""
    feed_url = feed.get("feed_url") or entry.get("feed", {}).get("feed_url") or entry.get("url") or ""
    site_url = feed.get("site_url") or entry.get("feed", {}).get("site_url") or ""
    author = entry.get("author", "") or ""
    article = normalized_article(
        url=entry.get("url", ""),
        title=entry.get("title", "") or entry.get("url", ""),
        source=feed_title,
        feed_url=feed_url,
        feed_title=feed_title,
        author=author,
        published=published,
        thumbnail=None,
        summary=make_preview(content_text, limit=300),
        content_text=content_text,
        content_html="",
        content_status="summary_only",
        metadata={
            "source_format": "miniflux",
            "feed_categories": feed_categories or [],
            "site_url": site_url,
            "content_text": content_text,
            "miniflux_entry_id": entry.get("id"),
            "miniflux_feed_id": feed.get("id") or entry.get("feed", {}).get("id"),
            "status": entry.get("status"),
            "starred": entry.get("starred", False),
            "miniflux_crawler": feed.get("crawler", False),
        },
    )
    article["id"] = make_article_id(article["url"])
    return article


def fetch_articles_for_feed(feed: Dict, limit: int = 50) -> List[Dict]:
    ensured = ensure_feed(feed.get("url", ""), feed.get("title", ""))
    feed_id = ensured.get("id")
    if feed_id is None:
        rss_debug(f"Miniflux feed response missing 'id' for {feed.get('url', '')}", "failure")
        return []
    refresh_feed(feed_id)
    entries = get_feed_entries(feed_id, limit=limit)
    return [miniflux_entry_to_article(entry, ensured, feed.get("categories", [])) for entry in entries if entry.get("url")]
