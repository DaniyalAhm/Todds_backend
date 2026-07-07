from flask import Flask, jsonify
from bs4 import BeautifulSoup
import requests
import html
from format import *
import trafilatura
import json
import re
import hashlib

app = Flask(__name__)

FRESHRSS_API_URL = "http://freshrss/api/greader.php/reader/api/0/stream/contents/reading-list"
AUTH_TOKEN = "YOUR_TOKEN"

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


def first_img(raw_html):
    if not raw_html:
        return None

    soup = BeautifulSoup(raw_html, "html.parser")
    img = soup.find("img")

    if img:
        return img.get("src") or img.get("data-src")

    return None


def get_thumbnail(item):
    # 1. enclosure
    for enc in item.get("enclosure", []):
        if enc.get("type", "").startswith("image/"):
            return enc.get("href") or enc.get("url")

    # 2. content image
    content = item.get("content", {}).get("content", "")
    thumb = first_img(content)
    if thumb:
        return thumb

    # 3. summary image
    summary = item.get("summary", {}).get("content", "")
    thumb = first_img(summary)
    if thumb:
        return thumb

    return None
def make_preview(text, limit=300):
    if not text:
        return ""

    if len(text) <= limit:
        return text

    return text[:limit].rsplit(" ", 1)[0] + "..."

def fetch_full_article(url):
    if not url:
        return ""

    try:
        downloaded = trafilatura.fetch_url(url)

        if not downloaded:
            return ""

        text = trafilatura.extract(
            downloaded,
            include_comments=False,
            include_tables=False,
            favor_recall=True
        )

        return text or ""

    except Exception as e:
        return ""

def split_into_paragraphs(text):
    if not text:
        return []

    # If article already has line breaks, use those first
    paragraphs = [
        p.strip()
        for p in re.split(r"\n+", text)
        if len(p.strip()) > 40
    ]

    # If no natural line breaks, group sentences into paragraph-sized chunks
    if len(paragraphs) <= 1:
        sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z“])", text)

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
def normalize_article(item):
    raw_content = item.get("content", {}).get("content", "")
    raw_summary = item.get("summary", {}).get("content", "")

    clean_content = clean_html(raw_content)
    clean_summary = clean_html(raw_summary)

    freshrss_text = max([clean_content, clean_summary], key=len)

    link = None
    if item.get("canonical"):
        link = item["canonical"][0].get("href")
    elif item.get("alternate"):
        link = item["alternate"][0].get("href")

    if has_good_content(freshrss_text):
        full_text = freshrss_text
        content_status = "full_freshrss"
    else:
        scraped_text = fetch_full_article(link)

        if len(scraped_text) > len(freshrss_text):
            full_text = scraped_text
            content_status = "full_scraped"
        elif freshrss_text:
            full_text = freshrss_text
            content_status = "summary_only"
        else:
            full_text = ""
            content_status = "failed"

    return {
        "id": make_article_id(link),
        "title": html.unescape(item.get("title", "")),
        "url": link,
        "source": item.get("origin", {}).get("title"),
        "published": item.get("published"),
        "thumbnail": get_thumbnail(item),
        "summary": make_preview(full_text),
        "content": split_into_paragraphs(full_text),
        "content_status": content_status,
        "content_length": len(full_text),
    }
