from sqlalchemy import text
from db import engine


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
                content
            )
            VALUES (
                :id,
                :title,
                :url,
                :source,
                :published,
                :thumbnail,
                :summary,
                :content
            )
            ON CONFLICT (id) DO UPDATE SET
                title = EXCLUDED.title,
                url = EXCLUDED.url,
                source = EXCLUDED.source,
                published = EXCLUDED.published,
                thumbnail = EXCLUDED.thumbnail,
                summary = EXCLUDED.summary,
                content = EXCLUDED.content;
        """), {
            "id": article.get("id"),
            "title": article.get("title"),
            "url": article.get("url"),
            "source": article.get("source"),
            "published": article.get("published"),
            "thumbnail": article.get("thumbnail"),
            "summary": article.get("summary"),
            "content": article.get("content"),
        })


def get_articles(limit=100):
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
