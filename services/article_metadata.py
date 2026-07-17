import html
import json
import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Dict, List, Optional
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from format import make_article_id, make_preview, split_into_paragraphs
from logging_utils import get_logger
from services.schema_classifier import top_label_score


ARTICLE_TYPES = {
    "article",
    "newsarticle",
    "blogposting",
    "report",
    "analysisnewsarticle",
    "reportagenewsarticle",
    "opinionnewsarticle",
    "reviewnewsarticle",
}
TITLE_FIELDS = ("headline", "name", "title")
DESCRIPTION_FIELDS = ("description", "abstract")
AUTHOR_FIELDS = ("author", "creator", "byline")
PUBLISHER_FIELDS = ("publisher", "sourceOrganization", "provider")
PUBLISHED_FIELDS = ("datePublished", "dateCreated", "uploadDate", "publishedAt")
MODIFIED_FIELDS = ("dateModified", "updatedAt", "lastReviewed")
IMAGE_FIELDS = ("image", "thumbnailUrl", "primaryImageOfPage")
SCHEMA_NODE_LABELS = (
    "article",
    "news article",
    "publisher",
    "author",
    "person",
    "organization",
    "web page",
    "image",
)


def parse_datetime(value: Any) -> Optional[int]:
    if value is None or value == "":
        return None

    if isinstance(value, (int, float)):
        return int(value)

    value = str(value).strip()
    if not value:
        return None

    if value.isdigit():
        return int(value)

    try:
        parsed = parsedate_to_datetime(value)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return int(parsed.timestamp())
    except (TypeError, ValueError, IndexError):
        pass

    try:
        normalized = value.replace("Z", "+00:00")
        parsed = datetime.fromisoformat(normalized)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return int(parsed.timestamp())
    except (TypeError, ValueError):
        return None


def compact_string(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, list):
        value = ", ".join(compact_string(v) for v in value if compact_string(v))
    if isinstance(value, dict):
        value = value.get("name") or value.get("@id") or value.get("url") or ""
    return html.unescape(str(value)).strip()


def meta_content(soup: BeautifulSoup, *names: str) -> str:
    for name in names:
        tag = (
            soup.find("meta", attrs={"property": name})
            or soup.find("meta", attrs={"name": name})
            or soup.find("meta", attrs={"itemprop": name})
        )
        if tag and tag.get("content"):
            return tag["content"].strip()
    return ""


def meta_contents(soup: BeautifulSoup, *names: str) -> List[str]:
    values = []
    for name in names:
        for tag in soup.find_all("meta"):
            if tag.get("property") == name or tag.get("name") == name or tag.get("itemprop") == name:
                value = compact_string(tag.get("content"))
                if value and value not in values:
                    values.append(value)
    return values


def absolute_url(value: str, base_url: str) -> str:
    value = compact_string(value)
    if not value:
        return ""
    return urljoin(base_url, value)


def _walk_json(value: Any, nodes: List[Dict], depth: int = 0):
    if depth > 12:
        return
    if isinstance(value, list):
        for item in value:
            _walk_json(item, nodes, depth + 1)
        return
    if not isinstance(value, dict):
        return

    if value not in nodes:
        nodes.append(value)
    for nested in value.values():
        if isinstance(nested, (dict, list)):
            _walk_json(nested, nodes, depth + 1)


def _json_nodes(soup: BeautifulSoup) -> List[Dict]:
    nodes = []

    def add_node(value: Any):
        _walk_json(value, nodes)

    for script in soup.find_all("script", attrs={"type": re.compile(r"(ld\+json|application/json)", re.I)}):
        try:
            add_node(json.loads(script.string or script.get_text() or ""))
        except (TypeError, ValueError, json.JSONDecodeError):
            continue

    return nodes


def _node_type(node: Dict) -> List[str]:
    value = node.get("@type") or []
    if isinstance(value, str):
        value = [value]
    return [compact_string(item).lower() for item in value]


def _heuristic_score(node: Dict) -> int:
    node_types = _node_type(node)
    score = 0
    if ARTICLE_TYPES.intersection(node_types):
        score += 20
    if any(node.get(field) for field in TITLE_FIELDS):
        score += 4
    if any(node.get(field) for field in PUBLISHED_FIELDS):
        score += 4
    if any(node.get(field) for field in AUTHOR_FIELDS):
        score += 3
    if any(node.get(field) for field in DESCRIPTION_FIELDS):
        score += 2
    return score


def _article_score(node: Dict) -> int:
    score = _heuristic_score(node)
    if score < 20:
        zero_shot_score = top_label_score(node, SCHEMA_NODE_LABELS, "article")
        if zero_shot_score >= 0.7:
            score += 12
        elif zero_shot_score >= 0.45:
            score += 6
    return score


def _article_node(nodes: List[Dict]) -> Dict:
    scored = sorted(((node, _article_score(node)) for node in nodes), key=lambda item: item[1], reverse=True)
    if scored and scored[0][1] > 0:
        return scored[0][0]
    return {}


def _first_node_value(node: Dict, fields) -> Any:
    for field in fields:
        value = node.get(field)
        if value:
            return value
    return ""


def _name_from_jsonld(value: Any) -> str:
    if isinstance(value, list):
        names = [_name_from_jsonld(item) for item in value]
        return ", ".join(name for name in names if name)
    if isinstance(value, dict):
        return compact_string(value.get("name") or value.get("headline") or value.get("@id"))
    return compact_string(value)


def _image_from_jsonld(value: Any, base_url: str) -> str:
    if isinstance(value, list):
        for item in value:
            image = _image_from_jsonld(item, base_url)
            if image:
                return image
        return ""
    if isinstance(value, dict):
        return absolute_url(value.get("url") or value.get("contentUrl") or "", base_url)
    return absolute_url(value, base_url)


def _keywords_from_value(value: Any) -> List[str]:
    if not value:
        return []
    if isinstance(value, list):
        values = [compact_string(item) for item in value]
    else:
        values = re.split(r",|;", compact_string(value))
    return [item.strip() for item in values if item and item.strip()]


def _section_from_node(node: Dict) -> str:
    return compact_string(
        node.get("articleSection")
        or node.get("section")
        or node.get("genre")
        or node.get("category")
    )


def extract_page_metadata(url: str, html_content: str, extracted: Optional[Dict] = None) -> Dict:
    soup = BeautifulSoup(html_content or "", "html.parser")
    extracted = extracted or {}
    nodes = _json_nodes(soup)
    article_node = _article_node(nodes)
    heuristic_score = _heuristic_score(article_node) if article_node else 0
    used_zero_shot = article_node and heuristic_score < 20
    if used_zero_shot:
        logger = get_logger(__name__)
        logger.info("Falling back to zero-shot classification for %s (heuristic score %d < 20)", url, heuristic_score)
    article_node_zero_shot_score = top_label_score(article_node, SCHEMA_NODE_LABELS, "article") if used_zero_shot else 0.0

    canonical = soup.find("link", attrs={"rel": "canonical"})
    canonical_url = absolute_url(canonical.get("href"), url) if canonical and canonical.get("href") else ""
    canonical_url = canonical_url or absolute_url(meta_content(soup, "og:url"), url) or url

    title = (
        compact_string(extracted.get("title"))
        or compact_string(_first_node_value(article_node, TITLE_FIELDS))
        or compact_string(meta_content(soup, "og:title", "twitter:title", "parsely-title"))
        or compact_string(soup.title.string if soup.title else "")
    )
    if not title:
        h1 = soup.find("h1")
        title = compact_string(h1.get_text(" ", strip=True) if h1 else "")

    author = (
        compact_string(extracted.get("author"))
        or _name_from_jsonld(_first_node_value(article_node, AUTHOR_FIELDS))
        or compact_string(meta_content(
            soup,
            "author",
            "article:author",
            "byline",
            "byl",
            "dc.creator",
            "DC.creator",
            "parsely-author",
            "sailthru.author",
            "cXenseParse:author",
        ))
    )
    if not author:
        for selector in ("[rel='author']", ".byline", ".author", "[class*='author']", "[class*='byline']"):
            tag = soup.select_one(selector)
            if tag:
                author = re.sub(r"^\s*by\s+", "", tag.get_text(" ", strip=True), flags=re.IGNORECASE).strip()
                if author:
                    break

    published_raw = (
        compact_string(extracted.get("date"))
        or compact_string(_first_node_value(article_node, PUBLISHED_FIELDS))
        or meta_content(
            soup,
            "article:published_time",
            "article:published",
            "datePublished",
            "datepublished",
            "pubdate",
            "publish-date",
            "publish_date",
            "date",
            "dc.date",
            "DC.date.issued",
            "parsely-pub-date",
            "sailthru.date",
            "cXenseParse:recs:publishtime",
        )
    )
    modified_raw = (
        compact_string(_first_node_value(article_node, MODIFIED_FIELDS))
        or meta_content(soup, "article:modified_time", "dateModified", "datemodified", "lastmod", "last-modified")
    )
    if not published_raw:
        time_tag = soup.find("time")
        if time_tag:
            published_raw = compact_string(time_tag.get("datetime") or time_tag.get_text(" ", strip=True))

    description = (
        compact_string(extracted.get("description"))
        or compact_string(_first_node_value(article_node, DESCRIPTION_FIELDS))
        or compact_string(meta_content(soup, "og:description", "description", "twitter:description"))
    )
    site_name = (
        compact_string(extracted.get("source"))
        or _name_from_jsonld(_first_node_value(article_node, PUBLISHER_FIELDS))
        or compact_string(meta_content(soup, "og:site_name", "application-name", "al:ios:app_name"))
    )
    image = (
        _image_from_jsonld(_first_node_value(article_node, IMAGE_FIELDS), url)
        or absolute_url(meta_content(soup, "og:image", "twitter:image", "twitter:image:src"), url)
    )

    categories = []
    categories.extend(_keywords_from_value(article_node.get("keywords")))
    for value in meta_contents(soup, "article:tag", "keywords", "news_keywords", "parsely-tags", "sailthru.tags"):
        categories.extend(_keywords_from_value(value))
    seen = set()
    categories = [c for c in categories if not (c.lower() in seen or seen.add(c.lower()))]

    lang = compact_string(soup.html.get("lang") if soup.html else "")
    section = _section_from_node(article_node) or meta_content(soup, "article:section", "parsely-section", "sailthru.vertical")

    return {
        "canonical_url": canonical_url,
        "title": title or "Untitled page",
        "author": author,
        "published": parse_datetime(published_raw),
        "published_raw": published_raw,
        "modified": parse_datetime(modified_raw),
        "modified_raw": modified_raw,
        "description": description,
        "site_name": site_name,
        "language": lang,
        "image": image,
        "categories": categories,
        "section": section,
        "schema_selection_strategy": "zero_shot_fallback" if used_zero_shot else "heuristic_only",
        "schema_selection_score": article_node_zero_shot_score,
    }


def normalized_article(
    *,
    url: str,
    title: str,
    source: str = "",
    author: str = "",
    published: Optional[int] = None,
    thumbnail: Optional[str] = None,
    photos: Optional[List[str]] = None,
    content_text: str = "",
    content_html: str = "",
    content_status: str = "failed",
    feed_url: str = "",
    feed_title: str = "",
    guid: str = "",
    summary: str = "",
    metadata: Optional[Dict] = None,
) -> Dict:
    metadata = metadata or {}
    canonical_url = metadata.get("canonical_url") or url
    content = split_into_paragraphs(content_text)
    summary = summary or make_preview(content_text)

    if content_text:
        metadata["content_text"] = content_text
        metadata["content_length"] = len(content_text)
    if content_html:
        metadata["content_html"] = content_html

    return {
        "id": make_article_id(canonical_url),
        "title": title or metadata.get("title") or "Untitled article",
        "url": canonical_url,
        "source": source or metadata.get("site_name") or "",
        "feed_url": feed_url,
        "feed_title": feed_title,
        "author": author or metadata.get("author") or "",
        "guid": guid,
        "date": published if published is not None else metadata.get("published"),
        "published": published if published is not None else metadata.get("published"),
        "thumbnail": thumbnail or metadata.get("image"),
        "photos": photos or [],
        "summary": summary,
        "content": content,
        "content_status": content_status,
        "metadata": metadata,
    }


def has_value(value: Any) -> bool:
    if value is None:
        return False
    if value == "":
        return False
    if value == [] or value == {}:
        return False
    return True


def merge_metadata(existing: Optional[Dict], incoming: Optional[Dict]) -> Dict:
    merged = dict(existing or {})
    for key, value in (incoming or {}).items():
        if has_value(value):
            merged[key] = value
        elif key not in merged:
            merged[key] = value
    return merged


def merge_articles(existing: Optional[Dict], incoming: Dict) -> Dict:
    if not existing:
        return incoming

    merged = dict(existing)
    for key, value in incoming.items():
        if key == "metadata":
            continue
        if key == "photos":
            photos = []
            for src in (existing.get("photos") or []) + (value or []):
                if src and src not in photos:
                    photos.append(src)
            merged[key] = photos
            continue
        if key == "content":
            if value:
                merged[key] = value
            continue
        if has_value(value):
            merged[key] = value
        elif key not in merged:
            merged[key] = value

    merged["metadata"] = merge_metadata(existing.get("metadata"), incoming.get("metadata"))
    return merged
