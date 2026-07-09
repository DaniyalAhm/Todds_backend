import html
from typing import Dict, List, Optional
from urllib.parse import urljoin
from xml.etree import ElementTree

from format import clean_html, extract_images, first_img, has_good_content
from services.article_metadata import extract_page_metadata, normalized_article, parse_datetime as normalized_parse_datetime
from services.article_scraper import fetch_full_article


IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".avif", ".svg", ".bmp", ".ico"}


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def direct_children(element, name: str):
    return [child for child in list(element) if local_name(child.tag) == name]


def first_child(element, *names: str):
    wanted = {name.lower() for name in names}
    for child in list(element):
        if local_name(child.tag) in wanted:
            return child
    return None


def child_text(element, *names: str) -> str:
    child = first_child(element, *names)
    if child is None or child.text is None:
        return ""
    return child.text.strip()


def child_html(element, *names: str) -> str:
    child = first_child(element, *names)
    if child is None:
        return ""
    if child.text and len(list(child)) == 0:
        return child.text.strip()
    parts = []
    if child.text:
        parts.append(child.text)
    for nested in list(child):
        parts.append(ElementTree.tostring(nested, encoding="unicode", method="html"))
        if nested.tail:
            parts.append(nested.tail)
    return "".join(parts).strip()


def parse_datetime(value: str) -> Optional[int]:
    return normalized_parse_datetime(value)


def rss_link(item) -> str:
    link = child_text(item, "link")
    if link:
        return link
    guid = child_text(item, "guid")
    if guid.startswith("http://") or guid.startswith("https://"):
        return guid
    return ""


def rss_guid(item) -> str:
    return child_text(item, "guid", "id")


def rss_author(item) -> str:
    return child_text(item, "author", "creator")


def rss_categories(item) -> List[str]:
    categories = []
    for child in direct_children(item, "category"):
        value = (child.text or child.attrib.get("term") or "").strip()
        if value:
            categories.append(html.unescape(value))
    return categories


def atom_link(entry) -> str:
    for link in direct_children(entry, "link"):
        rel = (link.attrib.get("rel") or "alternate").lower()
        href = link.attrib.get("href")
        if href and rel == "alternate":
            return href
    for link in direct_children(entry, "link"):
        href = link.attrib.get("href")
        if href:
            return href
    return child_text(entry, "id")


def atom_author(entry) -> str:
    author = first_child(entry, "author")
    if author is None:
        return ""
    return child_text(author, "name") or child_text(author, "email") or (author.text or "").strip()


def atom_categories(entry) -> List[str]:
    categories = []
    for child in direct_children(entry, "category"):
        value = child.attrib.get("label") or child.attrib.get("term") or (child.text or "")
        value = value.strip()
        if value:
            categories.append(html.unescape(value))
    return categories


def _looks_like_image(url: str) -> bool:
    path = url.split("?")[0].lower()
    dot = path.rfind(".")
    return dot != -1 and path[dot:] in IMAGE_EXTENSIONS


def _get_media_url(child) -> Optional[str]:
    url = child.attrib.get("url")
    if not url:
        return None
    name = local_name(child.tag)
    if name == "thumbnail":
        return url
    medium = child.attrib.get("medium", "")
    content_type = child.attrib.get("type", "").lower()
    if medium == "image" or content_type.startswith("image/"):
        return url
    if name == "content" and not medium and not content_type and _looks_like_image(url):
        return url
    return None


def _media_search(element, first_only: bool = False):
    urls = []
    for child in list(element):
        name = local_name(child.tag)
        if name == "group":
            result = _media_search(child, first_only)
            if first_only and result:
                return result[0]
            urls.extend(result)
        elif name in {"thumbnail", "content", "enclosure"}:
            url = _get_media_url(child)
            if url:
                if first_only:
                    return url
                if url not in urls:
                    urls.append(url)
    return urls if not first_only else None


def media_thumbnail(element) -> Optional[str]:
    result = _media_search(element, first_only=True)
    return result if isinstance(result, str) else None


def media_images(element) -> List[str]:
    result = _media_search(element, first_only=False)
    return result if isinstance(result, list) else []


def article_from_parts(
    title: str,
    link: str,
    source: str,
    feed_url: str,
    feed_title: str,
    published: Optional[int],
    raw_content: str,
    raw_summary: str = "",
    thumbnail: Optional[str] = None,
    photos: Optional[List[str]] = None,
    author: str = "",
    guid: str = "",
    categories: Optional[List[str]] = None,
    feed_categories: Optional[List[str]] = None,
    metadata: Optional[Dict] = None,
) -> Optional[Dict]:
    link = html.unescape(link or "").strip()
    title = html.unescape(title or "").strip()
    if not link or not title:
        return None

    author = html.unescape(author or "").strip()
    guid = html.unescape(guid or "").strip()
    categories = categories or []
    feed_categories = feed_categories or []

    full_text = ""
    full_html = None
    content_status = "failed"
    scrape_error = None
    scrape_status = None
    scrape_extractor = None
    all_photos = list(photos or [])
    scraped = None
    scraped_page_metadata = {}

    clean_content = clean_html(raw_content)
    clean_summary = clean_html(raw_summary)
    feed_text = max([clean_content, clean_summary], key=len)

    if has_good_content(feed_text):
        full_text = feed_text
        content_status = "full_feed"
    else:
        scraped = fetch_full_article(link)
        scraped_text = scraped["text"]
        full_html = scraped.get("html")
        scrape_error = scraped.get("error")
        scrape_status = scraped.get("status_code")
        scrape_extractor = scraped.get("extractor")
        if scraped.get("raw_html"):
            scraped_page_metadata = extract_page_metadata(link, scraped["raw_html"])
        if scraped_text and len(scraped_text) > len(feed_text):
            full_text = scraped_text
            content_status = "full_scraped"
        elif feed_text:
            full_text = feed_text
            content_status = "summary_only"
        else:
            full_text = ""
            content_status = "failed"

    for src in extract_images(raw_content, base_url=link):
        if src not in all_photos:
            all_photos.append(src)
    for src in extract_images(raw_summary, base_url=link):
        if src not in all_photos:
            all_photos.append(src)
    if full_html:
        for src in extract_images(full_html, base_url=link):
            if src not in all_photos:
                all_photos.append(src)

    if not all_photos and not full_html:
        scraped = scraped or fetch_full_article(link)
        full_html = full_html or scraped.get("html")
        if full_html:
            for src in extract_images(full_html, base_url=link):
                if src not in all_photos:
                    all_photos.append(src)
            if not scrape_error:
                scrape_error = scraped.get("error")
                scrape_status = scraped.get("status_code")
                scrape_extractor = scraped.get("extractor")
            if scraped.get("raw_html") and not scraped_page_metadata:
                scraped_page_metadata = extract_page_metadata(link, scraped["raw_html"])

    if scraped_page_metadata.get("image") and scraped_page_metadata["image"] not in all_photos:
        all_photos.insert(0, scraped_page_metadata["image"])

    thumbnail = (
        thumbnail
        or scraped_page_metadata.get("image")
        or first_img(raw_content, base_url=link)
        or first_img(raw_summary, base_url=link)
        or (first_img(full_html, base_url=link) if full_html else None)
    )

    extra_metadata = {}
    if full_html is not None:
        extra_metadata["content_html"] = full_html
    if scrape_error:
        extra_metadata["scrape_error"] = scrape_error
        extra_metadata["scrape_status_code"] = scrape_status
    if scrape_extractor:
        extra_metadata["content_extractor"] = scrape_extractor

    article_metadata = {
        **(metadata or {}),
        **scraped_page_metadata,
        **extra_metadata,
        "canonical_url": scraped_page_metadata.get("canonical_url") or link,
        "title": title or scraped_page_metadata.get("title", ""),
        "author": author or scraped_page_metadata.get("author", ""),
        "published": published or scraped_page_metadata.get("published"),
        "guid": guid,
        "categories": categories,
        "feed_categories": feed_categories,
        "feed_url": feed_url,
        "feed_title": feed_title,
        "content_length": len(full_text),
        "raw_content_length": len(raw_content or ""),
        "raw_summary_length": len(raw_summary or ""),
    }

    return normalized_article(
        url=link,
        title=title,
        source=source,
        feed_url=feed_url,
        feed_title=feed_title,
        author=author or scraped_page_metadata.get("author", ""),
        guid=guid,
        published=published or scraped_page_metadata.get("published"),
        thumbnail=thumbnail,
        photos=all_photos,
        content_text=full_text,
        content_html=full_html or "",
        content_status=content_status,
        metadata=article_metadata,
    )


def parse_rss(root, feed_url: str, feed_title: str, feed_categories: List[str], limit: int) -> List[Dict]:
    channel = first_child(root, "channel")
    if channel is None:
        channel = root
    source = child_text(channel, "title") or feed_title
    feed_description = child_text(channel, "description", "subtitle")
    feed_site_url = child_text(channel, "link")
    articles = []
    for item in direct_children(channel, "item")[:limit]:
        article = article_from_parts(
            title=child_text(item, "title"),
            link=rss_link(item),
            source=source,
            feed_url=feed_url,
            feed_title=source,
            published=parse_datetime(child_text(item, "pubdate", "published", "updated", "date")),
            raw_content=child_html(item, "encoded", "content"),
            raw_summary=child_html(item, "description", "summary"),
            thumbnail=media_thumbnail(item),
            photos=media_images(item),
            author=rss_author(item),
            guid=rss_guid(item),
            categories=rss_categories(item),
            feed_categories=feed_categories,
            metadata={
                "feed_description": feed_description,
                "feed_site_url": feed_site_url,
                "source_format": "rss",
            },
        )
        if article:
            articles.append(article)
    return articles


def parse_atom(root, feed_url: str, feed_title: str, feed_categories: List[str], limit: int) -> List[Dict]:
    source = child_text(root, "title") or feed_title
    feed_description = child_text(root, "subtitle")
    feed_site_url = atom_link(root)
    articles = []
    for entry in direct_children(root, "entry")[:limit]:
        article = article_from_parts(
            title=child_text(entry, "title"),
            link=atom_link(entry),
            source=source,
            feed_url=feed_url,
            feed_title=source,
            published=parse_datetime(child_text(entry, "published", "updated")),
            raw_content=child_html(entry, "content"),
            raw_summary=child_html(entry, "summary"),
            thumbnail=media_thumbnail(entry),
            photos=media_images(entry),
            author=atom_author(entry),
            guid=child_text(entry, "id"),
            categories=atom_categories(entry),
            feed_categories=feed_categories,
            metadata={
                "feed_description": feed_description,
                "feed_site_url": feed_site_url,
                "source_format": "atom",
            },
        )
        if article:
            articles.append(article)
    return articles
