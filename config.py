import os
from dataclasses import dataclass, field
from datetime import timedelta


def env_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.lower() in {"1", "true", "yes", "on"}


def env_csv(name: str, default: str = "") -> list[str]:
    value = os.getenv(name, default)
    return [item.strip() for item in value.split(",") if item.strip()]


@dataclass(frozen=True)
class BackendConfig:
    database_url: str | None = os.getenv("DATABASE_URL")
    initial_user: str | None = os.getenv("INTIAL_USER") or os.getenv("INITIAL_USER")
    initial_password: str | None = os.getenv("INTIAL_PASSWORD") or os.getenv("INITIAL_PASSWORD")
    initial_name: str | None = os.getenv("INTIAL_NAME") or os.getenv("INITIAL_NAME")
    initial_email: str | None = os.getenv("INTIAL_EMAIL") or os.getenv("INITIAL_EMAIL")
    secret_key: str | None = os.getenv("SECRET_KEY")
    cors_origins: list[str] = field(default_factory=lambda: env_csv("CORS_ORIGINS", "http://localhost:3000,http://localhost:3032"))
    session_cookie_secure: bool = env_bool("SESSION_COOKIE_SECURE", False)
    session_cookie_samesite: str = os.getenv("SESSION_COOKIE_SAMESITE", "Lax")
    permanent_session_lifetime: timedelta = timedelta(days=int(os.getenv("PERMANENT_SESSION_DAYS", "30")))
    rss_debug: bool = env_bool("RSS_DEBUG", False)
    http_timeout_seconds: int = int(os.getenv("HTTP_TIMEOUT_SECONDS", "20"))
    use_crawlee_fallback: bool = env_bool("USE_CRAWLEE_FALLBACK", True)
    ingest_enrich_limit: int = int(os.getenv("INGEST_ENRICH_LIMIT", "10"))
    scrape_timeout_seconds: int = int(os.getenv("SCRAPE_TIMEOUT_SECONDS", "30"))
    feed_fetch_concurrency: int = int(os.getenv("FEED_FETCH_CONCURRENCY", "16"))
    crawlee_max_concurrency: int = int(os.getenv("CRAWLEE_MAX_CONCURRENCY", "4"))
    rsshub_url: str = os.getenv("RSSHUB_URL", "http://localhost:1200")
    browserless_url: str = os.getenv("BROWSERLESS_URL", "http://browserless:3000")
    miniflux_url: str = os.getenv("MINIFLUX_URL", "http://miniflux:8080").rstrip("/")
    miniflux_username: str = os.getenv("MINIFLUX_USERNAME", "")
    miniflux_password: str = os.getenv("MINIFLUX_PASSWORD", "")
    miniflux_category_title: str = os.getenv("MINIFLUX_CATEGORY_TITLE", "Todd's Deck")
    hf_zero_shot_enabled: bool = env_bool("HF_ZERO_SHOT_ENABLED", True)
    hf_zero_shot_model: str = os.getenv("HF_ZERO_SHOT_MODEL", "facebook/bart-large-mnli")
    log_level: str = os.getenv("LOG_LEVEL", "INFO").upper()


settings = BackendConfig()
