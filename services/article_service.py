from sqlalchemy import text
from db import engine
from flask import jsonify
import json
def get_articles_from_db():
    with engine.begin() as conn:
        result = conn.execute(
            text("""
                SELECT
                    id,
                    title,
                    url,
                    source,
                    published,
                    thumbnail,
                    content,
                    summary,
                    content_status
                FROM articles
                ORDER BY published DESC NULLS LAST, created_at DESC
            """)
        )

        articles = [dict(row._mapping) for row in result]

    return (articles)

def save_article(article):
    with engine.begin() as conn:
        conn.execute(text("""
            INSERT INTO articles (
                id,
                title,
                url,
                source,
                published,
                thumbnail,
                summary,
                content,
                content_status
            )
            VALUES (
                :id,
                :title,
                :url,
                :source,
                :published,
                :thumbnail,
                :summary,
                CAST(:content AS jsonb),
                :content_status
            )
                ON CONFLICT (id) DO UPDATE SET
                title = EXCLUDED.title,
                url = EXCLUDED.url,
                source = EXCLUDED.source,
                published = EXCLUDED.published,
                thumbnail = EXCLUDED.thumbnail,
                summary = EXCLUDED.summary,
                content = EXCLUDED.content,

                content_status = EXCLUDED.content_status;
        """), {
            "id": article.get("id"),
            "title": article.get("title"),
            "url": article.get("url"),
            "source": article.get("source"),
            "published": article.get("published"),
            "thumbnail": article.get("thumbnail"),
            "summary": article.get("summary"),
            "content": json.dumps(article.get('content'))
,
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
                published,
                thumbnail,
                summary,
                content,
                created_at
            FROM articles
            ORDER BY published DESC NULLS LAST
            LIMIT :limit;
        """), {"limit": limit})

        return [dict(row._mapping) for row in result]


def save_articles(articles):
    for article in articles:
        save_article(article)
