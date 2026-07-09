from logging_utils import get_logger
from services.article_parser import parse_article
from services.article_service import save_article
from services.rss_service import fetch_articles_from_feeds
from services.users_service import get_all_feed_sources


logger = get_logger(__name__)


def existing_parse_is_complete(article):
    if not article or article.get("content_status") in ("summary_only", "failed", None):
        return False
    metadata = article.get("metadata") or {}
    content = article.get("content") or []
    has_content = bool(metadata.get("content_text") or metadata.get("content_html") or content)
    has_metadata = bool(article.get("title") and (article.get("published") or article.get("author") or article.get("source") or article.get("thumbnail")))
    return has_content and has_metadata


def enrich_articles_after_ingest(entries, limit=10):
    enriched_count = 0
    failed_count = 0

    for entry in entries:
        if enriched_count >= limit:
            break
        if entry.get("content_status") != "summary_only":
            continue

        url = (entry.get("url") or "").strip()
        if not url:
            continue

        try:
            parsed = parse_article(url)
            if parsed.get("content_status") == "failed":
                failed_count += 1
                continue

            article = dict(entry)
            article.update({
                "title": parsed.get("title") or article.get("title"),
                "url": parsed.get("url") or article.get("url"),
                "source": parsed.get("source") or article.get("source"),
                "author": parsed.get("author") or article.get("author"),
                "published": parsed.get("published") if parsed.get("published") is not None else article.get("published"),
                "thumbnail": parsed.get("thumbnail") or article.get("thumbnail"),
                "photos": parsed.get("photos") or article.get("photos", []),
                "content_status": parsed.get("content_status") or article.get("content_status"),
            })

            metadata = dict(article.get("metadata") or {})
            metadata.update(parsed.get("metadata") or {})
            if parsed.get("content_text"):
                metadata["content_text"] = parsed["content_text"]
            if parsed.get("content_html"):
                metadata["content_html"] = parsed["content_html"]
            article["metadata"] = metadata
            save_article(article)
            enriched_count += 1
        except Exception as exc:
            failed_count += 1
            logger.warning("Could not enrich article", extra={"url": url, "error": str(exc)})

    return {"enriched_count": enriched_count, "enrich_failed_count": failed_count}


def sync_articles_from_feeds(enrich_limit=10):
    feeds = get_all_feed_sources()
    if not feeds:
        return {"message": "No feeds found", "saved_count": 0, "feeds_checked": 0}

    rss_feeds = [feed for feed in feeds if feed.get("type", "rss") == "rss"]
    entries = fetch_articles_from_feeds(rss_feeds, limit_per_feed=50)
    entries.sort(key=lambda article: article.get("published") or 0, reverse=True)

    saved_count = 0
    for entry in entries:
        try:
            save_article(entry)
            saved_count += 1
        except Exception as exc:
            logger.warning("Could not save article", extra={"article_id": entry.get("id"), "error": str(exc)})

    enrichment = enrich_articles_after_ingest(entries, limit=enrich_limit)
    return {
        "message": f"Checked {len(feeds)} feeds, saved {saved_count} articles",
        "saved_count": saved_count,
        "feeds_checked": len(feeds),
        "entries_found": len(entries),
        "enriched_count": enrichment["enriched_count"],
        "enrich_failed_count": enrichment["enrich_failed_count"],
    }
