import os
import re
from typing import Dict, Optional, Tuple
from urllib.parse import urljoin

import bleach
import json as _json
import requests
import trafilatura
from bs4 import BeautifulSoup

from format import extract_article_content
from services.article_metadata import extract_page_metadata, normalized_article, parse_datetime
from services.crawlee_scraper import fetch_with_crawlee
from services.http_client import HTTP_SESSION
from logging_utils import get_logger

ALLOWED_TAGS = [
    "p", "br", "strong", "em", "b", "i",
    "h1", "h2", "h3", "h4",
    "blockquote", "ul", "ol", "li", "a",
]

ALLOWED_ATTRIBUTES = {
    "a": ["href", "title", "target", "rel"],
}

DOWNLOAD_HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

USE_CRAWLEE_FALLBACK = os.getenv("USE_CRAWLEE_FALLBACK", "1").lower() in {"1", "true", "yes", "on"}
logger = get_logger(__name__)


def _sanitize_html(raw_html: str) -> str:
    cleaned = bleach.clean(
        raw_html or "",
        tags=ALLOWED_TAGS,
        attributes=ALLOWED_ATTRIBUTES,
        strip=True,
    )

    soup = BeautifulSoup(cleaned, "html.parser")
    for a in soup.find_all("a"):
        a["target"] = "_blank"
        a["rel"] = "noopener noreferrer"

    return str(soup)


def _apply_prefetched_metadata(page_meta: Dict, prefetched_meta: Dict, fallback_url: str) -> Dict:
    if not prefetched_meta:
        return page_meta

    updated = dict(page_meta)
    canonical_url = prefetched_meta.get("canonical_url") or prefetched_meta.get("final_url") or fallback_url
    if canonical_url:
        updated["canonical_url"] = canonical_url
    if prefetched_meta.get("title"):
        updated["title"] = prefetched_meta["title"]
    if prefetched_meta.get("author"):
        updated["author"] = prefetched_meta["author"]
    if prefetched_meta.get("description"):
        updated["description"] = prefetched_meta["description"]
    if prefetched_meta.get("site_name"):
        updated["site_name"] = prefetched_meta["site_name"]
    if prefetched_meta.get("image"):
        updated["image"] = prefetched_meta["image"]
    if prefetched_meta.get("language"):
        updated["language"] = prefetched_meta["language"]
    if prefetched_meta.get("published_raw"):
        updated["published_raw"] = prefetched_meta["published_raw"]
        updated["published"] = parse_datetime(prefetched_meta["published_raw"]) or updated.get("published")
    return updated


def _parse_srcset(srcset: str, base_url: str = "") -> list:
    urls = []
    for part in srcset.split(","):
        part = part.strip()
        if not part:
            continue
        tokens = part.split()
        src = tokens[0].strip()
        if src:
            if base_url and not src.startswith(("http://", "https://", "data:")):
                src = urljoin(base_url, src)
            if src not in urls:
                urls.append(src)
    return urls


def _extract_photos(html: str, base_url: str = "") -> tuple:
    soup = BeautifulSoup(html, "html.parser")
    photo_sources = []

    def add_url(src: str):
        if src and src not in photo_sources:
            if base_url and not src.startswith(("http://", "https://", "data:")):
                src = urljoin(base_url, src)
            photo_sources.append(src)

    for img in soup.find_all("img"):
        src = img.get("src") or img.get("data-src") or ""
        add_url(src.strip())
        for srcset_val in (img.get("srcset"), img.get("data-srcset")):
            if srcset_val:
                for u in _parse_srcset(srcset_val, base_url):
                    add_url(u)

    for picture in soup.find_all("picture"):
        for source in picture.find_all("source"):
            for srcset_val in (source.get("srcset"), source.get("data-srcset")):
                if srcset_val:
                    for u in _parse_srcset(srcset_val, base_url):
                        add_url(u)

    for video in soup.find_all("video"):
        poster = video.get("poster") or ""
        add_url(poster.strip())

    # deduplicate by normalizing
    seen = set()
    photos = []
    for url in photo_sources:
        key = url.split("?")[0].split("#")[0]
        if key not in seen:
            seen.add(key)
            photos.append(url)

    thumbnail = None
    for og in (
        soup.find("meta", attrs={"property": "og:image"}),
        soup.find("meta", attrs={"name": "og:image"}),
        soup.find("meta", attrs={"name": "twitter:image"}),
        soup.find("meta", attrs={"name": "twitter:image:src"}),
    ):
        if og and og.get("content"):
            thumbnail = og["content"].strip()
            if base_url and thumbnail and not thumbnail.startswith(("http://", "https://", "data:")):
                thumbnail = urljoin(base_url, thumbnail)
            break

    if not thumbnail and photos:
        # prefer the one with the widest query param
        sorted_photos = sorted(
            photos,
            key=lambda u: int(re.search(r"[?&]width=(\d+)", u).group(1)) if re.search(r"[?&]width=(\d+)", u) else 0,
            reverse=True,
        )
        thumbnail = sorted_photos[0]

    return photos, thumbnail


def _download(url: str, timeout: float = 30.0) -> Tuple[Optional[str], Dict]:
    diagnostics = {
        "direct_attempted": True,
        "direct_status": None,
        "direct_error": None,
        "crawlee_attempted": USE_CRAWLEE_FALLBACK,
        "crawlee_status": None,
        "crawlee_error": None,
        "crawlee_metadata": None,
    }

    try:
        response = HTTP_SESSION.get(url, headers=DOWNLOAD_HEADERS, timeout=timeout)
        diagnostics["direct_status"] = response.status_code
        response.raise_for_status()
        return response.text, diagnostics
    except requests.Timeout:
        logger.warning("Timeout downloading %s", url)
        diagnostics["direct_error"] = "Request timed out"
        return None, diagnostics
    except requests.ConnectionError as e:
        logger.warning("Connection error downloading %s: %s", url, e)
        diagnostics["direct_error"] = f"Connection failed: {e}"
        return None, diagnostics
    except requests.RequestException as e:
        logger.warning("HTTP error downloading %s: %s", url, e)
        diagnostics["direct_error"] = str(e)
    if USE_CRAWLEE_FALLBACK:
        try:
            crawlee_result = fetch_with_crawlee(url, scrape_timeout=timeout)
            if crawlee_result.get("html"):
                diagnostics["crawlee_status"] = 200
                diagnostics["crawlee_metadata"] = crawlee_result.get("metadata") or {}
                return crawlee_result["html"], diagnostics
            diagnostics["crawlee_status"] = 0
            diagnostics["crawlee_error"] = crawlee_result.get("error") or "Empty Crawlee response"
        except Exception as e:
            diagnostics["crawlee_status"] = 0
            diagnostics["crawlee_error"] = str(e)
    return None, diagnostics


def parse_article(url: str, timeout: float = 30.0) -> Dict:
    if not url:
        return {
            "content_status": "failed",
            "error": "Article URL is required",
        }

    downloaded, diagnostics = _download(url, timeout=timeout)

    if not downloaded:
        return {
            "url": url,
            "content_status": "failed",
            "error": "Could not download article",
            "metadata": {
                "source_format": "web",
                "download_diagnostics": diagnostics,
            },
        }

    extracted = trafilatura.extract(
        downloaded,
        output_format="json",
        include_comments=False,
        include_tables=False,
        favor_precision=True,
        with_metadata=True,
    )

    content_text = ""
    extracted_meta = {}
    if extracted:
        try:
            parsed = _json.loads(extracted)
            extracted_meta = parsed
            content_text = parsed.get("raw_text") or parsed.get("text") or ""
        except (ValueError, TypeError):
            extracted_meta = {}

    content = extract_article_content(downloaded)
    if content.get("text") and len(content["text"]) > len(content_text):
        content_text = content["text"]
    cleaned_html = _sanitize_html(content.get("html") or "")

    photos, thumbnail = _extract_photos(downloaded, base_url=url)
    page_meta = extract_page_metadata(url, downloaded, extracted_meta)
    page_meta = _apply_prefetched_metadata(
        page_meta,
        diagnostics.get("crawlee_metadata") or {},
        url,
    )
    if page_meta.get("image") and page_meta["image"] not in photos:
        photos.insert(0, page_meta["image"])
    metadata = {
        **page_meta,
        "source_format": "web",
        "content_extractor": content.get("extractor"),
        "download_diagnostics": diagnostics,
    }

    if not content_text:
        article = normalized_article(
            url=url,
            title=page_meta.get("title", ""),
            author=page_meta.get("author", ""),
            source=page_meta.get("site_name", ""),
            published=page_meta.get("published"),
            thumbnail=thumbnail,
            photos=photos,
            content_html=cleaned_html,
            content_status="summary_only",
            metadata=metadata,
        )
        article["error"] = "Could not extract full article"
    else:
        article = normalized_article(
            url=url,
            title=page_meta.get("title", ""),
            author=page_meta.get("author", ""),
            source=page_meta.get("site_name", ""),
            published=page_meta.get("published"),
            thumbnail=thumbnail,
            photos=photos,
            content_text=content_text,
            content_html=cleaned_html,
            content_status="full",
            metadata=metadata,
        )

    article["date"] = article.get("published")
    article["content_text"] = content_text
    article["content_html"] = cleaned_html
    return article
