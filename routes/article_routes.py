import json
import os
import threading
import time
from datetime import datetime, timezone
from flask import Blueprint, request, jsonify, session, Response
from format import make_article_id
from logging_utils import get_logger
from services.article_service import get_article_by_id, get_articles_from_db, save_article
from services.users_service import get_all_feed_sources, retrieve_user_by_id
from services.rss_service import fetch_articles_from_feeds
from services.article_parser import parse_article


article_bp = Blueprint("article", __name__, url_prefix="/api")
INGEST_ENRICH_LIMIT = int(os.getenv("INGEST_ENRICH_LIMIT", "10"))
logger = get_logger(__name__)
_ingest_job_lock = threading.Lock()
_ingest_job_state = {
    "status": "idle",
    "started_at": None,
    "finished_at": None,
    "message": "",
    "result": None,
    "error": None,
    "user_id": None,
    "progress_current": 0,
    "progress_total": 0,
    "progress_message": "",
}


def _timestamp_now():
    return datetime.now(timezone.utc).isoformat()


def get_ingest_job_state():
    with _ingest_job_lock:
        return dict(_ingest_job_state)


def _set_ingest_job_state(**updates):
    with _ingest_job_lock:
        _ingest_job_state.update(updates)
        return dict(_ingest_job_state)


def start_ingest_job():
    with _ingest_job_lock:
        if _ingest_job_state["status"] == "running":
            return False, dict(_ingest_job_state)

        _ingest_job_state.update({
            "status": "running",
            "started_at": _timestamp_now(),
            "finished_at": None,
            "message": "Article refresh started. This can take a while.",
            "result": None,
            "error": None,
            "user_id": None,
        })

    def _run():
        try:
            result = sync_articles_from_feeds(enrich=False)
            _set_ingest_job_state(
                status="completed",
                finished_at=_timestamp_now(),
                message=result.get("message") or "Article refresh completed",
                result=result,
                error=None,
            )
        except Exception:
            logger.exception("Failed to refresh articles")
            _set_ingest_job_state(
                status="failed",
                finished_at=_timestamp_now(),
                message="Failed to refresh articles",
                result=None,
                error="Failed to refresh articles",
            )

    threading.Thread(target=_run, name="manual-article-ingest", daemon=True).start()
    return True, get_ingest_job_state()


def start_ingest_job_for_user(user_id):
    with _ingest_job_lock:
        if _ingest_job_state["status"] == "running" and _ingest_job_state.get("user_id") == user_id:
            current_state = dict(_ingest_job_state)
            current_state["message"] = "Your article refresh is still running. Wait for it to finish before starting another one."
            return False, current_state

        _ingest_job_state.update({
            "status": "running",
            "started_at": _timestamp_now(),
            "finished_at": None,
            "message": "Article refresh started. This can take a while.",
            "result": None,
            "error": None,
            "user_id": user_id,
        })

    def _run():
        try:
            result = sync_articles_from_feeds(enrich=False)
            _set_ingest_job_state(
                status="completed",
                finished_at=_timestamp_now(),
                message=result.get("message") or "Article refresh completed",
                result=result,
                error=None,
            )
        except Exception:
            logger.exception("Failed to refresh articles")
            _set_ingest_job_state(
                status="failed",
                finished_at=_timestamp_now(),
                message="Failed to refresh articles",
                result=None,
                error="Failed to refresh articles",
            )

    threading.Thread(target=_run, name="manual-article-ingest", daemon=True).start()
    return True, get_ingest_job_state()


def existing_parse_is_complete(article):
    if not article or article.get("content_status") in ("summary_only", "failed", None):
        return False
    metadata = article.get("metadata") or {}
    content = article.get("content") or []
    has_content = bool(metadata.get("content_text") or metadata.get("content_html") or content)
    has_metadata = bool(article.get("title") and (article.get("published") or article.get("author") or article.get("source") or article.get("thumbnail")))
    return has_content and has_metadata


def enrich_articles_after_ingest(entries, limit=INGEST_ENRICH_LIMIT):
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
                "date": parsed.get("date") if parsed.get("date") is not None else article.get("date"),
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
        except Exception as e:
            failed_count += 1
            logger.warning("Could not enrich article %s: %s", url, e)

    return {
        "enriched_count": enriched_count,
        "enrich_failed_count": failed_count,
    }


def build_persistable_article(entry):
    if entry.get("content_status") == "full" and existing_parse_is_complete(entry):
        return entry

    url = (entry.get("url") or "").strip()
    if not url:
        return None

    parsed = parse_article(url)
    if parsed.get("content_status") != "full":
        return None

    article = dict(entry)
    article.update({
        "title": parsed.get("title") or article.get("title"),
        "url": parsed.get("url") or article.get("url"),
        "source": parsed.get("source") or article.get("source"),
        "author": parsed.get("author") or article.get("author"),
        "date": parsed.get("date") if parsed.get("date") is not None else article.get("date"),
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
    article["content"] = parsed.get("content") or article.get("content") or []
    article["summary"] = parsed.get("summary") or article.get("summary")
    return article

def sync_articles_from_feeds(enrich=True):
    """Fetch saved RSS feeds directly and save articles to the database."""
    feeds = get_all_feed_sources()

    if not feeds:
        _set_ingest_job_state(progress_current=0, progress_total=0, progress_message="No feeds found")
        return {
            "message": "No feeds found",
            "saved_count": 0,
            "feeds_checked": 0
        }

    rss_feeds = [feed for feed in feeds if feed.get("type", "rss") == "rss"]
    total_feeds = len(rss_feeds)
    _set_ingest_job_state(progress_current=0, progress_total=total_feeds, progress_message=f"Fetching articles from {total_feeds} feeds...")

    entries = fetch_articles_from_feeds(rss_feeds, limit_per_feed=50)
    entries.sort(key=lambda article: article.get("published") or 0, reverse=True)

    total_entries = len(entries)
    saved_count = 0
    parse_failed_count = 0
    for i, entry in enumerate(entries):
        _set_ingest_job_state(
            progress_current=i + 1,
            progress_total=total_entries,
            progress_message=f"Saving article {i + 1} of {total_entries}...",
        )
        try:
            article = build_persistable_article(entry)
            if not article:
                parse_failed_count += 1
                continue
            save_article(article)
            saved_count += 1
        except Exception as e:
            logger.warning("Could not save article %s: %s", entry.get("id"), e)
            continue

    enrichment = {"enriched_count": 0, "enrich_failed_count": 0}
    if enrich:
        enrichment = enrich_articles_after_ingest(entries)

    return {
        "message": f"Checked {len(feeds)} feeds, saved {saved_count} articles",
        "saved_count": saved_count,
        "feeds_checked": len(feeds),
        "entries_found": len(entries),
        "parse_failed_count": parse_failed_count,
        "enriched_count": enrichment["enriched_count"],
        "enrich_failed_count": enrichment["enrich_failed_count"],
    }

@article_bp.route("/ingest/", methods=["POST"])
def ingest_articles():
    if "user_id" not in session:
        return jsonify({"error": "Authorization required"}), 401
    started, job_state = start_ingest_job_for_user(session["user_id"])
    status_code = 202 if started else 409
    return jsonify(job_state), status_code


@article_bp.route("/ingest/status", methods=["GET"])
def ingest_articles_status():
    if "user_id" not in session:
        return jsonify({"error": "Authorization required"}), 401
    return jsonify(get_ingest_job_state()), 200


@article_bp.route("/ingest/progress")
def ingest_progress():
    if "user_id" not in session:
        return jsonify({"error": "Authorization required"}), 401

    def generate():
        last_state = None
        while True:
            state = get_ingest_job_state()
            if state != last_state:
                last_state = state
                yield f"data: {json.dumps(state)}\n\n"
            if state["status"] in ("completed", "failed", "idle"):
                break
            time.sleep(0.5)

    return Response(generate(), mimetype="text/event-stream")


@article_bp.route("/fetch/", methods=["GET"])
def get_articles():
    if "user_id" not in session:
        return jsonify({"error": "Authorization required"}), 401
    category_id = request.args.get("category_id")
    articles = get_articles_from_db()
    if not articles:
        sync_articles_from_feeds()
        articles = get_articles_from_db()

    if category_id:
        user_data = retrieve_user_by_id(session["user_id"])
        if user_data:
            for cat in user_data.get("categories", []):
                if cat.get("id") == category_id:
                    feed_urls = {f.get("url") for f in cat.get("feeds", []) if f.get("url")}
                    articles = [a for a in articles if a.get("feed_url") in feed_urls]
                    break

    return jsonify(articles), 200

@article_bp.route("/articles/parse", methods=["POST"])
def parse_article_route():
    if "user_id" not in session:
        return jsonify({"error": "Authorization required"}), 401
    data = request.get_json(silent=True) or {}
    url = (data.get("url") or "").strip()

    if not url:
        return jsonify({"error": "Article URL is required"}), 400

    if not url.startswith(("http://", "https://")):
        return jsonify({"error": "Invalid URL scheme"}), 400

    article_id = make_article_id(url)
    existing = get_article_by_id(article_id)

    if existing_parse_is_complete(existing) and not data.get("force"):
        content_html = None
        if existing.get("metadata"):
            content_html = existing["metadata"].get("content_html")

        return jsonify({
            "url": existing.get("url", url),
            "title": existing.get("title", ""),
            "author": existing.get("author", ""),
            "date": existing.get("date", existing.get("published", "")),
            "source": existing.get("source", ""),
            "published": existing.get("published"),
            "thumbnail": existing.get("thumbnail"),
            "photos": existing.get("photos", []),
            "content_text": "\n".join(existing.get("content", [])),
            "content_html": content_html or "",
            "content_status": existing.get("content_status", "full"),
            "metadata": existing.get("metadata", {}),
        }), 200

    result = parse_article(url)

    if result["content_status"] == "failed":
        logger.warning("Article parse failed for %s: %s", url, result.get("metadata", {}).get("download_diagnostics"))
        if "Could not download" in result.get("error", ""):
            return jsonify(result), 502
        return jsonify(result), 200

    try:
        content_text = result.get("content_text", "")
        content_html = result.get("content_html", "")
        article = dict(result)
        article.pop("content_text", None)
        article.pop("content_html", None)
        metadata = dict(article.get("metadata") or {})
        if content_text:
            metadata["content_text"] = content_text
        if content_html:
            metadata["content_html"] = content_html
        article["metadata"] = metadata
        save_article(article)
    except Exception:
        logger.exception("Could not save parsed article %s", result.get("id", article_id))

    return jsonify(result), 200
