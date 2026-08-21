"""Structured application logging with secret redaction.

Logs must be useful for diagnosing failures without ever exposing credentials.

Reference: docs/14_DEPLOYMENT_AND_CONFIGURATION.md sections 41, 42
           docs/05_SYSTEM_ARCHITECTURE.md section 32
"""

from __future__ import annotations

import json
import logging
import re
import sys
from typing import Any, Iterable

REDACTED = "***REDACTED***"

# Key names whose values must never appear in logs, matched inside
# "key=value", "key: value" and '"key": "value"' shapes.
_SENSITIVE_KEY_PATTERN = re.compile(
    r"(?i)\b("
    r"password|passwd|secret|token|api[_-]?key|authorization|auth|credential"
    r")\b\s*[=:]\s*[\"']?([^\s\"',}]+)"
)

# Credentials embedded in a connection URL, e.g. postgresql://user:pw@host
_URL_CREDENTIALS_PATTERN = re.compile(r"(?i)\b([a-z][a-z0-9+.\-]*://)([^/\s:@]+):([^/\s@]+)@")


class SecretRedactingFilter(logging.Filter):
    """Redacts known secret values and common credential patterns."""

    def __init__(self, secret_values: Iterable[str] = ()) -> None:
        super().__init__()
        # Longest first, so a longer secret is redacted before any substring.
        self._secrets = sorted(
            {s for s in secret_values if s and len(s) >= 4}, key=len, reverse=True
        )

    def redact(self, text: str) -> str:
        for secret in self._secrets:
            if secret in text:
                text = text.replace(secret, REDACTED)
        text = _URL_CREDENTIALS_PATTERN.sub(rf"\1\2:{REDACTED}@", text)
        text = _SENSITIVE_KEY_PATTERN.sub(rf"\1={REDACTED}", text)
        return text

    def filter(self, record: logging.LogRecord) -> bool:
        # Render args into the message now so redaction covers them too.
        try:
            message = record.getMessage()
        except Exception:  # noqa: BLE001 - never let logging break the request
            message = str(record.msg)
        record.msg = self.redact(message)
        record.args = ()
        return True


class JsonFormatter(logging.Formatter):
    """Emits one JSON object per line."""

    _RESERVED = {
        "args", "asctime", "created", "exc_info", "exc_text", "filename",
        "funcName", "levelname", "levelno", "lineno", "module", "msecs",
        "message", "msg", "name", "pathname", "process", "processName",
        "relativeCreated", "stack_info", "thread", "threadName", "taskName",
    }

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        # Carry through structured extras (e.g. run_id, failure_id).
        for key, value in record.__dict__.items():
            if key not in self._RESERVED and not key.startswith("_"):
                payload[key] = value
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def configure_logging(level: str = "INFO", secret_values: Iterable[str] = ()) -> None:
    """Install the root logging configuration.

    Safe to call more than once; existing handlers are replaced.
    """
    redaction_filter = SecretRedactingFilter(secret_values)

    handler = logging.StreamHandler(stream=sys.stdout)
    handler.setFormatter(JsonFormatter())
    handler.addFilter(redaction_filter)

    root = logging.getLogger()
    for existing in list(root.handlers):
        root.removeHandler(existing)
    root.addHandler(handler)
    root.setLevel(level.upper())

    # Uvicorn installs its own handlers; route them through ours so that
    # redaction applies to access and error logs as well.
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        uvicorn_logger = logging.getLogger(name)
        uvicorn_logger.handlers = [handler]
        uvicorn_logger.propagate = False


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
