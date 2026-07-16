from sqlalchemy import text
from db import engine
import json
from services.article_metadata import merge_articles


def _decode_article_json(article):
    if not article:
        return article
    if isinstance(article.get("content"), str):
        article["content"] = json.loads(article["content"])
    if isinstance(article.get("photos"), str):
        article["photos"] = json.loads(article["photos"])
    if isinstance(article.get("metadata"), str):
        article["metadata"] = json.loads(article["metadata"])
    return article


def get_articles_from_db():
    try:
        with engine.begin() as conn:
            result = conn.execute(
                text("""
                    SELECT
                        id,
                        title,
                        url,
                        source,
                        feed_url,
                        feed_title,
                        author,
                        guid,
                        date,
                        published,
                        thumbnail,
                        photos,
                        content,
                        summary,
                        metadata,
                        content_status
                    FROM articles
                    ORDER BY published DESC NULLS LAST, created_at DESC
                """)
            )

            articles = []
            for row in result:
                article = dict(row._mapping)
                articles.append(_decode_article_json(article))
        return articles
    except Exception as e:
        print(f"Error fetching articles from DB: {e}")
        return []

def save_article(article):
    with engine.begin() as conn:
        existing = conn.execute(
            text("""
                SELECT
                    id, title, url, source, feed_url, feed_title,
                    author, guid, date, published, thumbnail, photos,
                    content, summary, metadata, content_status
                FROM articles
                WHERE id = :id
            """),
            {"id": article.get("id")},
        ).fetchone()
        if existing is not None:
            article = merge_articles(_decode_article_json(dict(existing._mapping)), article)

        conn.execute(text("""
            INSERT INTO articles (
                id,
                title,
                url,
                source,
                feed_url,
                feed_title,
                author,
                guid,
                date,
                published,
                thumbnail,
                photos,
                summary,
                content,
                metadata,
                content_status
            )
            VALUES (
                :id,
                :title,
                :url,
                :source,
                :feed_url,
                :feed_title,
                :author,
                :guid,
                :date,
                :published,
                :thumbnail,
                CAST(:photos AS jsonb),
                :summary,
                CAST(:content AS jsonb),
                CAST(:metadata AS jsonb),
                :content_status
            )
                ON CONFLICT (id) DO UPDATE SET
                title = EXCLUDED.title,
                url = EXCLUDED.url,
                source = EXCLUDED.source,
                feed_url = EXCLUDED.feed_url,
                feed_title = EXCLUDED.feed_title,
                author = EXCLUDED.author,
                guid = EXCLUDED.guid,
                date = EXCLUDED.date,
                published = EXCLUDED.published,
                thumbnail = EXCLUDED.thumbnail,
                photos = EXCLUDED.photos,
                summary = EXCLUDED.summary,
                content = EXCLUDED.content,
                metadata = EXCLUDED.metadata,
                content_status = EXCLUDED.content_status;
        """), {
            "id": article.get("id"),
            "title": article.get("title"),
            "url": article.get("url"),
            "source": article.get("source"),
            "feed_url": article.get("feed_url"),
            "feed_title": article.get("feed_title"),
            "author": article.get("author"),
            "guid": article.get("guid"),
            "date": article.get("date"),
            "published": article.get("published"),
            "thumbnail": article.get("thumbnail"),
            "photos": json.dumps(article.get("photos") or []),
            "summary": article.get("summary"),
            "content": json.dumps(article.get("content")),
            "metadata": json.dumps(article.get("metadata") or {}),
            "content_status": article.get("content_status"),
        })


def get_articles(limit=1000):
    with engine.begin() as conn:
        result = conn.execute(text("""
            SELECT
                id,
                title,
                url,
                source,
                feed_url,
                feed_title,
                author,
                guid,
                date,
                published,
                thumbnail,
                photos,
                summary,
                content,
                metadata,
                created_at
            FROM articles
            ORDER BY published DESC NULLS LAST
            LIMIT :limit;
        """), {"limit": limit})

        articles = []
        for row in result:
            article = dict(row._mapping)
            articles.append(_decode_article_json(article))
        return articles


def save_articles(articles):
    for article in articles:
        save_article(article)


def get_article_by_id(article_id: str):
    try:
        with engine.begin() as conn:
            result = conn.execute(
                text("""
                    SELECT
                        id, title, url, source, feed_url, feed_title,
                        author, guid, date, published, thumbnail, photos,
                        content, summary, metadata, content_status
                    FROM articles
                    WHERE id = :id
                """),
                {"id": article_id}
            )
            row = result.fetchone()
            if row is None:
                return None
            article = dict(row._mapping)
            return _decode_article_json(article)
    except Exception as e:
        print(f"Error fetching article {article_id}: {e}")
        return None
