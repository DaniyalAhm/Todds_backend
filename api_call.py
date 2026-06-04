from flask import Flask, jsonify, request
from flask_cors import CORS
from sqlalchemy import text
from db import engine, init_db

app = Flask(__name__)
CORS(app)

init_db()


@app.route("/api/articles", methods=["GET"])
def get_articles():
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
            ORDER BY published DESC NULLS LAST;
        """))

        articles = [dict(row._mapping) for row in result]

    return jsonify(articles)

@app.route("/api/identify_privilege", methods=["GET"])
def get_articles():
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
            ORDER BY published DESC NULLS LAST;
        """))

        articles = [dict(row._mapping) for row in result]

    return jsonify(articles)

@app.route("/api/articles", methods=["POST"])
def post_article():
    article = request.get_json()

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
        """), article)

    return jsonify({"message": "Article saved"}), 201
