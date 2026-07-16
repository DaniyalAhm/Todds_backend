import json

from sqlalchemy import text

def rebuild_feed_registry():
    from db import engine

    if engine is None:
        return
    with engine.begin() as conn:
        result = conn.execute(text("SELECT categories FROM users"))
        feeds_by_url = {}
        for row in result.mappings():
            raw = row.get("categories")
            if raw is None:
                continue
            categories = json.loads(raw) if isinstance(raw, str) else (raw if isinstance(raw, (list, tuple)) else [])
            for category in categories:
                if not isinstance(category, dict):
                    continue
                category_name = category.get("name")
                for feed in category.get("feeds", []):
                    if not isinstance(feed, dict):
                        continue
                    feed_url = (feed.get("url") or "").strip()
                    if not feed_url:
                        continue
                    existing = feeds_by_url.setdefault(feed_url, {
                        "url": feed_url,
                        "title": feed.get("title", ""),
                        "type": feed.get("type") or "rss",
                        "source_kind": feed.get("source_kind") or "direct",
                        "route": feed.get("route"),
                        "miniflux_feed_id": feed.get("miniflux_feed_id"),
                        "request_limit": int(feed.get("request_limit") or 50),
                        "categories": [],
                    })
                    if not existing["title"] and feed.get("title"):
                        existing["title"] = feed.get("title", "")
                    if feed.get("source_kind") == "rsshub":
                        existing["source_kind"] = "rsshub"
                    if feed.get("route"):
                        existing["route"] = feed.get("route")
                    if existing.get("miniflux_feed_id") is None and feed.get("miniflux_feed_id") is not None:
                        existing["miniflux_feed_id"] = feed.get("miniflux_feed_id")
                    if feed.get("request_limit") is not None:
                        existing["request_limit"] = int(feed.get("request_limit") or 50)
                    if category_name and category_name not in existing["categories"]:
                        existing["categories"].append(category_name)

        active_urls = set(feeds_by_url.keys())

        for feed in feeds_by_url.values():
            conn.execute(
                text("""
                    INSERT INTO feed_sources (url, title, type, source_kind, route, miniflux_feed_id, request_limit, categories)
                    VALUES (:url, :title, :type, :source_kind, :route, :miniflux_feed_id, :request_limit, CAST(:categories AS jsonb))
                    ON CONFLICT (url) DO UPDATE SET
                        title = EXCLUDED.title,
                        type = EXCLUDED.type,
                        source_kind = EXCLUDED.source_kind,
                        route = EXCLUDED.route,
                        miniflux_feed_id = EXCLUDED.miniflux_feed_id,
                        request_limit = EXCLUDED.request_limit,
                        categories = EXCLUDED.categories,
                        updated_at = CURRENT_TIMESTAMP
                """),
                {
                    "url": feed["url"],
                    "title": feed["title"],
                    "type": feed["type"],
                    "source_kind": feed["source_kind"],
                    "route": feed["route"],
                    "miniflux_feed_id": feed["miniflux_feed_id"],
                    "request_limit": int(feed.get("request_limit") or 50),
                    "categories": json.dumps(feed["categories"]),
                },
            )

        if active_urls:
            conn.execute(
                text("DELETE FROM feed_sources WHERE url NOT IN :active_urls"),
                {"active_urls": tuple(active_urls)},
            )


def get_feed_registry():
    from db import engine

    if engine is None:
        return []
    with engine.begin() as conn:
        rows = conn.execute(text("""
            SELECT url, title, type, source_kind, route, miniflux_feed_id, request_limit, categories
            FROM feed_sources
            ORDER BY updated_at DESC, title ASC
        """))
        feeds = []
        for row in rows.mappings():
            feed = dict(row)
            if isinstance(feed.get("categories"), str):
                feed["categories"] = json.loads(feed["categories"])
            elif feed.get("categories") is None:
                feed["categories"] = []
            feeds.append(feed)
        return feeds
