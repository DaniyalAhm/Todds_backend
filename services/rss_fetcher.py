import html
import os
from dataclasses import dataclass
from typing import Dict, Optional
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

from services.http_client import HTTP_SESSION


RSS_DEBUG = os.getenv("RSS_DEBUG", "").lower() in {"1", "true", "yes", "on"}
FEED_ACCEPT = "application/rss+xml, application/atom+xml, application/xml, text/xml, application/feed+json, application/json, text/html;q=0.9, */*;q=0.8"
ACCESS_RETRY_STATUSES = {401, 403, 406, 429}

DEBUG_COLORS = {
    "neutral": "\033[94m",
    "success": "\033[92m",
    "failure": "\033[91m",
    "empty": "\033[93m",
}
DEBUG_RESET = "\033[0m"


@dataclass
class FeedFetchResult:
    url: str
    content: str = ""
    discovered_url: Optional[str] = None
    status_code: int = 0
    error: Optional[str] = None

    @property
    def ok(self) -> bool:
        return bool(self.content) and not self.error


def rss_debug(message: str, behavior: str = "neutral"):
    if not RSS_DEBUG:
        return
    color = DEBUG_COLORS.get(behavior, DEBUG_COLORS["neutral"])
    print(f"{color}[rss:{behavior}] {message}{DEBUG_RESET}", flush=True)


def response_looks_like_html(response: requests.Response) -> bool:
    content_type = response.headers.get("content-type", "").lower()
    body_start = response.text.lstrip()[:100].lower()
    return "html" in content_type or body_start.startswith("<!doctype html") or body_start.startswith("<html")


def origin_for_url(url: str) -> str:
    parsed = urlparse(url)
    if not parsed.scheme or not parsed.netloc:
        return url
    return f"{parsed.scheme}://{parsed.netloc}/"


def feed_headers(feed_url: str, mode: str = "browser", referer: Optional[str] = None) -> Dict[str, str]:
    if mode == "reader":
        return {
            "User-Agent": "Todds-Deck/1.0",
            "Accept": FEED_ACCEPT,
        }
    if mode == "minimal":
        return {"Accept": FEED_ACCEPT}
    headers = {
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
        "Accept": FEED_ACCEPT,
        "Accept-Language": "en-US,en;q=0.9",
        "Cache-Control": "no-cache",
        "Pragma": "no-cache",
        "Sec-Fetch-Dest": "document",
        "Sec-Fetch-Mode": "navigate",
        "Sec-Fetch-Site": "same-origin",
        "Upgrade-Insecure-Requests": "1",
    }
    headers["Referer"] = referer or origin_for_url(feed_url)
    return headers


def get_with_feed_headers(feed_url: str, referer: Optional[str] = None) -> requests.Response:
    modes = ("browser", "reader", "minimal")
    last_response = None
    last_error = None
    for index, mode in enumerate(modes):
        try:
            response = HTTP_SESSION.get(
                feed_url,
                headers=feed_headers(feed_url, mode=mode, referer=referer),
                timeout=20,
                allow_redirects=True,
            )
            last_response = response
            if response.status_code not in ACCESS_RETRY_STATUSES:
                return response
            rss_debug(f"GET {feed_url} returned HTTP {response.status_code} with {mode} headers", "failure")
        except requests.RequestException as exc:
            last_error = exc
            if index == len(modes) - 1:
                raise
    if last_response is not None:
        return last_response
    if last_error:
        raise last_error
    raise requests.RequestException(f"Could not request {feed_url}")


def discover_feed_url(page_url: str, html_content: str) -> Optional[str]:
    soup = BeautifulSoup(html_content, "html.parser")
    candidates = []
    for link in soup.find_all("link"):
        rel = " ".join(link.get("rel", [])).lower()
        type_attr = html.unescape((link.get("type") or "").lower())
        href = link.get("href")
        if href and "alternate" in rel and type_attr in {"application/rss+xml", "application/atom+xml", "application/feed+json"}:
            candidates.append(href)
    if not candidates:
        return None
    return urljoin(page_url, candidates[0])


def fetch_feed_content(feed_url: str) -> FeedFetchResult:
    try:
        rss_debug(f"GET {feed_url}", "neutral")
        response = get_with_feed_headers(feed_url)
        response.raise_for_status()
        status_code = response.status_code
        resolved_url = feed_url

        if response_looks_like_html(response):
            discovered_url = discover_feed_url(feed_url, response.text)
            if not discovered_url:
                rss_debug(f"No feed link discovered at {feed_url}", "empty")
                return FeedFetchResult(url=feed_url, status_code=status_code, error="No feed link discovered")
            rss_debug(f"Discovered feed {discovered_url}", "neutral")
            response = get_with_feed_headers(discovered_url, referer=feed_url)
            response.raise_for_status()
            status_code = response.status_code
            resolved_url = discovered_url

        rss_debug(f"Fetched {resolved_url}", "success")
        return FeedFetchResult(
            url=resolved_url,
            discovered_url=resolved_url if resolved_url != feed_url else None,
            content=response.text,
            status_code=status_code,
        )
    except requests.Timeout:
        rss_debug(f"Fetch timed out for {feed_url}", "failure")
        return FeedFetchResult(url=feed_url, error="Request timed out")
    except requests.HTTPError as exc:
        status = exc.response.status_code if exc.response is not None else 0
        rss_debug(f"Fetch failed for {feed_url}: HTTP {status}", "failure")
        return FeedFetchResult(url=feed_url, status_code=status, error=f"HTTP {status}")
    except requests.RequestException as exc:
        rss_debug(f"Fetch failed for {feed_url}: {exc}", "failure")
        return FeedFetchResult(url=feed_url, error=str(exc))
