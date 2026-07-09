import logging
from collections import deque
from typing import Deque, Dict, List

from config import settings

_LOG_BUFFER: Deque[Dict[str, str]] = deque(maxlen=200)


class InMemoryLogHandler(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        _LOG_BUFFER.append({
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "timestamp": self.formatTime(record),
        })

    def formatTime(self, record: logging.LogRecord) -> str:
        formatter = logging.Formatter()
        return formatter.formatTime(record, "%Y-%m-%d %H:%M:%S")


def configure_logging() -> None:
    root_logger = logging.getLogger()
    if getattr(configure_logging, "_configured", False):
        return

    root_logger.setLevel(getattr(logging, settings.log_level, logging.INFO))
    formatter = logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")

    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(formatter)
    root_logger.addHandler(stream_handler)

    memory_handler = InMemoryLogHandler()
    memory_handler.setFormatter(formatter)
    root_logger.addHandler(memory_handler)
    configure_logging._configured = True


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)


def get_recent_logs(limit: int = 100) -> List[Dict[str, str]]:
    if limit <= 0:
        return []
    return list(_LOG_BUFFER)[-limit:]
