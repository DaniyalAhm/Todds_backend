import os
import uuid
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from services.feed_registry import rebuild_feed_registry
DATABASE_URL = os.getenv("DATABASE_URL")

if DATABASE_URL:
    engine = create_engine(DATABASE_URL)
    SessionLocal = sessionmaker(bind=engine)
else:
    engine = None
    SessionLocal = None


def init_db():
    if engine is None:
        print("Warning: DATABASE_URL not set, skipping DB init")
        return
    with engine.begin() as conn:
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS users (
                id SERIAL PRIMARY KEY,
                public_id TEXT UNIQUE,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                name TEXT,
                email TEXT UNIQUE,
                privilege INTEGER,
                categories JSONB DEFAULT '[]'::jsonb,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        """))
        conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS public_id TEXT;"))
        conn.execute(text("""
            UPDATE users
            SET public_id = md5(id::text || ':' || username || ':' || created_at::text)
            WHERE public_id IS NULL OR public_id = '';
        """))
        conn.execute(text("""
            CREATE UNIQUE INDEX IF NOT EXISTS idx_users_public_id
            ON users(public_id);
        """))

        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS articles (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                url TEXT,
                source TEXT,
                feed_url TEXT,
                feed_title TEXT,
                author TEXT,
                guid TEXT,
                date BIGINT,
                published BIGINT,
                thumbnail TEXT,
                summary TEXT,
                content JSONB DEFAULT '{}'::jsonb,
                metadata JSONB DEFAULT '{}'::jsonb,
                content_status TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        """
                          ))
        conn.execute(text("ALTER TABLE articles ADD COLUMN IF NOT EXISTS feed_url TEXT;"))
        conn.execute(text("ALTER TABLE articles ADD COLUMN IF NOT EXISTS feed_title TEXT;"))
        conn.execute(text("ALTER TABLE articles ADD COLUMN IF NOT EXISTS author TEXT;"))
        conn.execute(text("ALTER TABLE articles ADD COLUMN IF NOT EXISTS guid TEXT;"))
        conn.execute(text("ALTER TABLE articles ADD COLUMN IF NOT EXISTS date BIGINT;"))
        conn.execute(text("ALTER TABLE articles ADD COLUMN IF NOT EXISTS photos JSONB DEFAULT '[]'::jsonb;"))
        conn.execute(text("ALTER TABLE articles ADD COLUMN IF NOT EXISTS metadata JSONB DEFAULT '{}'::jsonb;"))
        conn.execute(text("UPDATE articles SET date = published WHERE date IS NULL AND published IS NOT NULL;"))
        conn.execute(text("ALTER TABLE articles DROP CONSTRAINT IF EXISTS articles_title_key;"))
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS feed_sources (
                url TEXT PRIMARY KEY,
                title TEXT,
                type TEXT NOT NULL DEFAULT 'rss',
                source_kind TEXT NOT NULL DEFAULT 'direct',
                route TEXT,
                miniflux_feed_id INTEGER,
                request_limit INTEGER NOT NULL DEFAULT 50,
                categories JSONB DEFAULT '[]'::jsonb,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        """))
        conn.execute(text("ALTER TABLE feed_sources ADD COLUMN IF NOT EXISTS miniflux_feed_id INTEGER;"))
        conn.execute(text("ALTER TABLE feed_sources ADD COLUMN IF NOT EXISTS request_limit INTEGER NOT NULL DEFAULT 50;"))
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS app_settings (
                key TEXT PRIMARY KEY,
                value JSONB NOT NULL,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        """))
    rebuild_feed_registry()
