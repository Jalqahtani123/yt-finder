"""Logging with a redaction filter so credentials never reach stdout."""

from __future__ import annotations

import logging
import re
from logging.handlers import RotatingFileHandler
from pathlib import Path

_PATTERNS = [
    re.compile(
        r"(?i)(authorization|x-goog-api-key|x-api-key|x-scoutos-key|api[_-]?key|client_secret|"
        r"access_token|refresh_token|password|token|secret)(['\"]?\s*[:=]\s*['\"]?)(bearer\s+)?"
        r"[^\s'\"&,}]+"
    ),
]
_BARE = [
    re.compile(r"sk-[A-Za-z0-9_\-]{12,}"),
    re.compile(r"AIza[0-9A-Za-z_\-]{20,}"),
    re.compile(r"https://(?:\w+\.)?discord(?:app)?\.com/api/webhooks/\S+"),
    re.compile(r"https://hooks\.slack\.com/\S+"),
    re.compile(r"/bot\d+:[A-Za-z0-9_\-]{20,}"),
    re.compile(r"(?i)bearer\s+[A-Za-z0-9._\-]{12,}"),
]


def redact(text: str) -> str:
    for pattern in _BARE:
        text = pattern.sub("[redacted]", text)
    for pattern in _PATTERNS:
        text = pattern.sub(lambda m: f"{m.group(1)}{m.group(2)}[redacted]", text)
    return text


class RedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = redact(record.getMessage())
        record.args = ()
        return True


class RedactingFormatter(logging.Formatter):
    """Also covers exception tracebacks, which filters never see."""

    def format(self, record: logging.LogRecord) -> str:
        return redact(super().format(record))


def configure_logging(level: str = "INFO", file: Path | None = None) -> None:
    handlers: list[logging.Handler] = [logging.StreamHandler()]
    if file:
        file.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(RotatingFileHandler(file, maxBytes=2_000_000, backupCount=3, encoding="utf-8"))
    root = logging.getLogger()
    for old in root.handlers:
        if isinstance(old, RotatingFileHandler):
            old.close()
    for handler in handlers:
        handler.setFormatter(RedactingFormatter("%(asctime)s %(levelname)-7s %(name)s  %(message)s"))
        handler.addFilter(RedactingFilter())
    root.handlers = handlers
    root.setLevel(level.upper())
    # These log full request URLs at INFO, which can carry query-string credentials.
    for noisy in ("httpx", "httpx2", "httpcore", "discord", "alembic"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
