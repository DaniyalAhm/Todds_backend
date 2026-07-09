import json
import threading
import time
from datetime import datetime, timezone

from sqlalchemy import text

from db import engine
from logging_utils import get_logger


logger = get_logger(__name__)

DEFAULT_SCHEDULE = {
    "enabled": False,
    "time_utc": "08:00",
    "last_run_date": None,
}

_scheduler_thread = None
_scheduler_lock = threading.Lock()


def _normalize_time_utc(value: str) -> str:
    parts = (value or "").split(":")
    if len(parts) != 2:
        raise ValueError("Time must use HH:MM in UTC")
    hour = int(parts[0])
    minute = int(parts[1])
    if hour < 0 or hour > 23 or minute < 0 or minute > 59:
        raise ValueError("Time must use HH:MM in UTC")
    return f"{hour:02d}:{minute:02d}"


def get_ingest_schedule():
    if engine is None:
        return dict(DEFAULT_SCHEDULE)
    with engine.begin() as conn:
        row = conn.execute(text("""
            SELECT value
            FROM app_settings
            WHERE key = 'rss_ingest_schedule'
        """)).scalar()

    if row is None:
        return dict(DEFAULT_SCHEDULE)

    payload = json.loads(row) if isinstance(row, str) else dict(row)
    schedule = dict(DEFAULT_SCHEDULE)
    schedule.update(payload)
    schedule["time_utc"] = _normalize_time_utc(schedule.get("time_utc", DEFAULT_SCHEDULE["time_utc"]))
    return schedule


def update_ingest_schedule(*, enabled: bool, time_utc: str):
    normalized_time = _normalize_time_utc(time_utc)
    schedule = dict(DEFAULT_SCHEDULE)
    schedule.update(get_ingest_schedule())
    schedule["enabled"] = bool(enabled)
    schedule["time_utc"] = normalized_time

    if engine is None:
        return schedule

    with engine.begin() as conn:
        conn.execute(text("""
            INSERT INTO app_settings (key, value, updated_at)
            VALUES ('rss_ingest_schedule', CAST(:value AS jsonb), CURRENT_TIMESTAMP)
            ON CONFLICT (key) DO UPDATE SET
                value = EXCLUDED.value,
                updated_at = CURRENT_TIMESTAMP
        """), {"value": json.dumps(schedule)})

    return schedule


def mark_ingest_schedule_ran(run_date: str):
    schedule = get_ingest_schedule()
    schedule["last_run_date"] = run_date

    if engine is None:
        return schedule

    with engine.begin() as conn:
        conn.execute(text("""
            INSERT INTO app_settings (key, value, updated_at)
            VALUES ('rss_ingest_schedule', CAST(:value AS jsonb), CURRENT_TIMESTAMP)
            ON CONFLICT (key) DO UPDATE SET
                value = EXCLUDED.value,
                updated_at = CURRENT_TIMESTAMP
        """), {"value": json.dumps(schedule)})

    return schedule


def run_scheduled_ingest_if_due(sync_callable):
    schedule = get_ingest_schedule()
    if not schedule.get("enabled"):
        return False

    now = datetime.now(timezone.utc)
    current_time = now.strftime("%H:%M")
    current_date = now.strftime("%Y-%m-%d")
    if current_time < schedule["time_utc"]:
        return False
    if schedule.get("last_run_date") == current_date:
        return False

    logger.info("Running scheduled RSS ingest for %s UTC", schedule["time_utc"])
    sync_callable(enrich=False)
    mark_ingest_schedule_ran(current_date)
    return True


def start_scheduler(sync_callable, poll_interval_seconds: int = 30):
    global _scheduler_thread

    if engine is None:
        logger.warning("Scheduler not started because database is unavailable")
        return

    with _scheduler_lock:
        if _scheduler_thread and _scheduler_thread.is_alive():
            return

        def _loop():
            while True:
                try:
                    run_scheduled_ingest_if_due(sync_callable)
                except Exception:
                    logger.exception("Scheduled RSS ingest failed")
                time.sleep(poll_interval_seconds)

        _scheduler_thread = threading.Thread(
            target=_loop,
            name="rss-ingest-scheduler",
            daemon=True,
        )
        _scheduler_thread.start()
