from flask import Flask, jsonify
from bs4 import BeautifulSoup
import requests
import html
from format import *
app = Flask(__name__)

FRESHRSS_API_URL = "http://freshrss/api/greader.php/reader/api/0/stream/contents/reading-list"
AUTH_TOKEN = "YOUR_TOKEN"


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


def normalize_article(item):
    raw_content = item.get("content", {}).get("content", "")
    raw_summary = item.get("summary", {}).get("content", "")

    link = None
    if item.get("canonical"):
        link = item["canonical"][0].get("href")
    elif item.get("alternate"):
        link = item["alternate"][0].get("href")

    return {
        "id": item.get("id"),
        "title": html.unescape(item.get("title", "")),
        "url": link,
        "source": item.get("origin", {}).get("title"),
        "published": item.get("published"),
        "thumbnail": get_thumbnail(item),
        "summary": clean_html(raw_summary),
        "content": clean_html(raw_content or raw_summary),
    }


