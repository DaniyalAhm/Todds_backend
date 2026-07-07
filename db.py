import os
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from werkzeug.security import generate_password_hash
import json
DATABASE_URL = os.getenv("DATABASE_URL")

engine = create_engine(DATABASE_URL)
SessionLocal = sessionmaker(bind=engine)

INTIAL_USER= os.getenv("INTIAL_USER")
INTIAL_PASSWORD= os.getenv("INTIAL_PASSWORD")
INTIAL_NAME= os.getenv("INTIAL_NAME")
INTIAL_EMAIL= os.getenv("INTIAL_EMAIL")


def init_db():
    with engine.begin() as conn:
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS users (
                id SERIAL PRIMARY KEY,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                name TEXT,
                email TEXT UNIQUE,
                privilege INTEGER,
                categories JSONB DEFAULT '[]'::jsonb,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        """))

        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS articles (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL UNIQUE,
                url TEXT,
                source TEXT,
                published BIGINT,
                thumbnail TEXT,
                summary TEXT,
                content JSONB DEFAULT '{}'::jsonb,
                content_status TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        """
                          ))
        result = conn.execute(text("""
            INSERT INTO users (
                username,
                password_hash,
                name,
                email,
                categories,
                privilege
            )
            VALUES (
                :username,
                :password_hash,
                :name,
                :email,
                CAST(:categories AS jsonb),
                :privilege
            )
        ON CONFLICT (username) DO NOTHING;
        """), {
            "username": INTIAL_USER,
            "password_hash": generate_password_hash(INTIAL_PASSWORD),
            "name": INTIAL_NAME,
            "email": INTIAL_EMAIL,
            "categories": json.dumps([]),
            "privilege":1 
        })

