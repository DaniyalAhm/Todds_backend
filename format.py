from urllib.parse import urljoin

from bs4 import BeautifulSoup
import html
import json
import os
import re
import trafilatura
import hashlib

BROWSER_HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept-Encoding": "gzip, deflate",
}

IMAGE_ATTRIBUTES = (
    "src",
    "data-src",
    "data-original",
    "data-lazy-src",
    "data-url",
    "data-image",
    "data-hi-res-src",
)
SRCSET_ATTRIBUTES = ("srcset", "data-srcset", "data-lazy-srcset")
CONTENT_SELECTORS = (
    "article",
    "main",
    "[role='main']",
    "[itemprop='articleBody']",
    "[data-testid*='article' i]",
    "[data-testid*='story' i]",
    "[data-testid*='body' i]",
    "[class*='article' i]",
    "[class*='story' i]",
    "[class*='content' i]",
    "[class*='body' i]",
    ".article-body",
    ".article-content",
    ".entry-content",
    ".post-content",
    ".story-body",
)
READABLE_BLOCK_TAGS = ("h1", "h2", "h3", "h4", "p", "blockquote", "li")
POSITIVE_CONTENT_RE = re.compile(r"article|story|content|body|main|post|entry", re.I)
NEGATIVE_CONTENT_RE = re.compile(r"nav|menu|footer|header|sidebar|aside|promo|advert|subscribe|related|share", re.I)
JSON_BODY_KEY_RE = re.compile(r"^(articleBody|articleText|body|content|text|plainText|paragraphs|blocks|sections)$", re.I)
JSON_TEXT_KEY_RE = re.compile(r"^(text|plainText|body|content|value)$", re.I)


def make_article_id(url: str) -> str:
    return hashlib.sha256(url.encode("utf-8")).hexdigest()


def has_good_content(text, min_length=1200):
    return text and len(text) >= min_length


def clean_html(raw_html):
    if not raw_html:
        return ""

    soup = BeautifulSoup(raw_html, "html.parser")

    for tag in soup(["script", "style", "iframe", "noscript"]):
        tag.decompose()

    return soup.get_text(" ", strip=True)


def _absolute_url(src, base_url=None):
    src = (src or "").strip()
    if not src:
        return ""
    if base_url and not src.startswith(("http://", "https://", "data:")):
        return urljoin(base_url, src)
    return src


def first_img(raw_html, base_url=None):
    if not raw_html:
        return None

    soup = BeautifulSoup(raw_html, "html.parser")
    img = soup.find("img")

    if img:
        for attr in IMAGE_ATTRIBUTES:
            src = _absolute_url(img.get(attr), base_url)
            if src:
                return src
        for attr in SRCSET_ATTRIBUTES:
            for src in _parse_srcset(img.get(attr) or "", base_url):
                if src:
                    return src

    return None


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


def extract_images(raw_html, base_url=None):
    if not raw_html:
        return []

    soup = BeautifulSoup(raw_html, "html.parser")
    urls = []

    def add_url(src):
        src = _absolute_url(src, base_url)
        if src and src not in urls:
            urls.append(src)

    for img in soup.find_all("img"):
        for attr in IMAGE_ATTRIBUTES:
            add_url(img.get(attr))
        for srcset_val in (img.get(attr) for attr in SRCSET_ATTRIBUTES):
            if srcset_val:
                for u in _parse_srcset(srcset_val, base_url):
                    add_url(u)

    for picture in soup.find_all("picture"):
        for source in picture.find_all("source"):
            for srcset_val in (source.get(attr) for attr in SRCSET_ATTRIBUTES):
                if srcset_val:
                    for u in _parse_srcset(srcset_val, base_url):
                        add_url(u)

    for video in soup.find_all("video"):
        add_url((video.get("poster") or "").strip())

    return urls


def make_preview(text, limit=300):
    if not text:
        return ""

    if len(text) <= limit:
        return text

    return text[:limit].rsplit(" ", 1)[0] + "..."


def _clean_soup_for_reading(raw_html):
    if not raw_html:
        return BeautifulSoup("", "html.parser")

    soup = BeautifulSoup(raw_html, "html.parser")
    for tag in soup(["script", "style", "iframe", "noscript", "svg", "form", "nav", "footer", "header", "aside"]):
        tag.decompose()
    return soup


def _best_content_candidate(soup):
    candidates = []
    for selector in CONTENT_SELECTORS:
        candidates.extend(soup.select(selector))
    if soup.body:
        candidates.append(soup.body)
    return max(candidates, key=_content_candidate_score, default=soup)


def _content_candidate_score(candidate):
    text = candidate.get_text(" ", strip=True)
    if not text:
        return 0

    attrs = " ".join(
        str(value)
        for key in ("class", "id", "role", "itemprop", "data-testid", "data-test-id")
        for value in ([candidate.get(key)] if not isinstance(candidate.get(key), list) else candidate.get(key))
        if value
    )
    paragraph_count = len(candidate.find_all(["p", "blockquote"]))
    heading_count = len(candidate.find_all(["h1", "h2", "h3"]))
    link_text_len = sum(len(a.get_text(" ", strip=True)) for a in candidate.find_all("a"))
    link_density = link_text_len / max(len(text), 1)

    score = len(text)
    score += paragraph_count * 120
    score += heading_count * 40
    if candidate.name == "article":
        score += 300
    if candidate.name == "main":
        score += 150
    if POSITIVE_CONTENT_RE.search(attrs):
        score += 250
    if NEGATIVE_CONTENT_RE.search(attrs):
        score -= 400
    if link_density > 0.35:
        score -= int(len(text) * link_density)
    return score


def fallback_extract_content(raw_html):
    soup = _clean_soup_for_reading(raw_html)
    candidate = _best_content_candidate(soup)

    blocks = []
    for tag in candidate.find_all(READABLE_BLOCK_TAGS):
        text = tag.get_text(" ", strip=True)
        text = re.sub(r"\s+", " ", text).strip()
        if len(text) < 25 and tag.name not in {"h1", "h2", "h3", "h4"}:
            continue
        blocks.append((tag.name, text))

    if not blocks:
        text = candidate.get_text("\n", strip=True)
        text = re.sub(r"\n{3,}", "\n\n", text)
        paragraphs = [part.strip() for part in re.split(r"\n+", text) if len(part.strip()) >= 25]
        blocks = [("p", paragraph) for paragraph in paragraphs]

    text = "\n\n".join(block_text for _, block_text in blocks)
    html_blocks = []
    for tag_name, block_text in blocks:
        output_tag = "p" if tag_name == "li" else tag_name
        html_blocks.append(f"<{output_tag}>{html.escape(block_text)}</{output_tag}>")

    return {
        "text": text,
        "html": "\n".join(html_blocks),
    }


def fallback_extract_text(raw_html):
    fallback = fallback_extract_content(raw_html)
    return fallback["text"]


def _paragraph_html(text):
    blocks = [part.strip() for part in re.split(r"\n{2,}", text or "") if part.strip()]
    if len(blocks) <= 1:
        blocks = [part.strip() for part in re.split(r"\n+", text or "") if part.strip()]
    return "\n".join(f"<p>{html.escape(block)}</p>" for block in blocks if len(block) >= 25)


def _json_script_values(raw_html):
    soup = BeautifulSoup(raw_html or "", "html.parser")
    values = []
    for script in soup.find_all("script", attrs={"type": re.compile(r"(ld\+json|application/json)", re.I)}):
        try:
            values.append(json.loads(script.string or script.get_text() or ""))
        except (TypeError, ValueError, json.JSONDecodeError):
            continue
    return values


def _text_from_json_value(value, depth=0):
    if depth > 12:
        return ""
    if isinstance(value, str):
        text = re.sub(r"\s+", " ", html.unescape(value)).strip()
        return text
    if isinstance(value, list):
        parts = [_text_from_json_value(item, depth + 1) for item in value]
        return "\n\n".join(part for part in parts if part)
    if isinstance(value, dict):
        parts = []
        for key, item in value.items():
            if JSON_TEXT_KEY_RE.search(str(key)):
                text = _text_from_json_value(item, depth + 1)
                if text:
                    parts.append(text)
        if parts:
            return "\n\n".join(parts)
    return ""


def _json_content_candidates(value, candidates=None, depth=0):
    if candidates is None:
        candidates = []
    if depth > 12:
        return candidates
    if isinstance(value, list):
        for item in value:
            _json_content_candidates(item, candidates, depth + 1)
        return candidates
    if not isinstance(value, dict):
        return candidates

    for key, item in value.items():
        if JSON_BODY_KEY_RE.search(str(key)):
            text = _text_from_json_value(item, depth + 1)
            if len(text) >= 120:
                candidates.append(text)
        if isinstance(item, (dict, list)):
            _json_content_candidates(item, candidates, depth + 1)
    return candidates


def fallback_extract_json_content(raw_html):
    candidates = []
    for value in _json_script_values(raw_html):
        candidates.extend(_json_content_candidates(value))
    if not candidates:
        return {"text": "", "html": ""}

    text = max(candidates, key=len)
    return {
        "text": text,
        "html": _paragraph_html(text),
    }


def extract_article_content(raw_html):
    if not raw_html:
        return {"text": "", "html": "", "extractor": "none"}

    text = trafilatura.extract(
        raw_html,
        include_comments=False,
        include_tables=False,
        favor_precision=True,
    )
    extractor = "trafilatura_precision"

    if not has_good_content(text, min_length=500):
        recalled = trafilatura.extract(
            raw_html,
            include_comments=False,
            include_tables=False,
            favor_recall=True,
        )
        if recalled and len(recalled) > len(text or ""):
            text = recalled
            extractor = "trafilatura_recall"

    if not has_good_content(text, min_length=250):
        json_fallback = fallback_extract_json_content(raw_html)
        if json_fallback["text"] and len(json_fallback["text"]) > len(text or ""):
            text = json_fallback["text"]
            extractor = "json_script_fallback"

    if not has_good_content(text, min_length=250):
        fallback = fallback_extract_content(raw_html)
        if fallback["text"] and len(fallback["text"]) > len(text or ""):
            text = fallback["text"]
            extractor = "beautifulsoup_fallback"

    content_html = trafilatura.extract(
        raw_html,
        output_format="html",
        include_comments=False,
        include_tables=False,
        favor_recall=extractor != "trafilatura_precision",
    )
    if not content_html and extractor == "json_script_fallback":
        content_html = json_fallback.get("html", "")
    if not content_html and extractor == "beautifulsoup_fallback":
        content_html = fallback.get("html", "")

    return {
        "text": text or "",
        "html": content_html or "",
        "extractor": extractor,
    }


def fetch_full_article(url):
    from services.article_scraper import fetch_full_article as fetch_article_impl

    return fetch_article_impl(url)


def split_into_paragraphs(text):
    if not text:
        return []

    paragraphs = [
        p.strip()
        for p in re.split(r"\n+", text)
        if len(p.strip()) > 40
    ]

    if len(paragraphs) <= 1:
        sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z\"„])", text)

        paragraphs = []
        current = ""

        for sentence in sentences:
            sentence = sentence.strip()

            if not sentence:
                continue

            if len(current) + len(sentence) < 550:
                current = f"{current} {sentence}".strip()
            else:
                if current:
                    paragraphs.append(current)
                current = sentence

        if current:
            paragraphs.append(current)

    return paragraphs
