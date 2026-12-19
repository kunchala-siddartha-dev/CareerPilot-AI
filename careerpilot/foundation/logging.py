"""Idempotent, PII-safe structured JSON logging for CareerPilot AI."""

from __future__ import annotations

import json
import logging
import re
import sys
import uuid
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any, TextIO

DEFAULT_LOGGER_NAME = "careerpilot"
_HANDLER_MARKER = "_careerpilot_managed_handler"
_DEFAULT_OPERATION_ID = "none"

_operation_id_var: ContextVar[str] = ContextVar("careerpilot_operation_id", default="")

REDACTED_VALUE = "[REDACTED]"
REDACTED_EMAIL = "[REDACTED_EMAIL]"
REDACTED_PHONE = "[REDACTED_PHONE]"
REDACTED_SECRET = "[REDACTED_SECRET]"  # noqa: S105

BLOCKED_LOG_KEYS: frozenset[str] = frozenset(
    {
        "password",
        "passwd",
        "token",
        "access_token",
        "refresh_token",
        "secret",
        "api_key",
        "apikey",
        "session_id",
        "authorization",
        "cookie",
        "email",
        "phone",
        "phone_number",
        "full_name",
        "candidate_name",
        "address",
        "resume_text",
        "extracted_text",
        "raw_text",
        "content",
        "filename",
        "original_filename",
    }
)

_STANDARD_RECORD_ATTRS: frozenset[str] = frozenset(
    {
        "args",
        "asctime",
        "created",
        "exc_info",
        "exc_text",
        "filename",
        "funcName",
        "levelname",
        "levelno",
        "lineno",
        "module",
        "msecs",
        "message",
        "msg",
        "name",
        "pathname",
        "process",
        "processName",
        "relativeCreated",
        "stack_info",
        "thread",
        "threadName",
        "taskName",
        "operation_id",
    }
)

_VALID_LOG_LEVELS: frozenset[str] = frozenset({"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"})
_MAX_OPERATION_ID_LEN = 64
_SAFE_OP_ID_RE = re.compile(r"^[A-Za-z0-9._-]+$")
_MAX_REDACT_DEPTH = 8
_CONTROL_CHAR_RE = re.compile(r"[\x00-\x1f\x7f]")

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_AUTH_HEADER_RE = re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._\-+/=]{8,}")
_URL_CRED_RE = re.compile(r"(https?://)([^:@/\s]+):([^@/\s]+)@")
_KEY_VALUE_SECRET_RE = re.compile(
    r"""(?i)(?<!\w)(?:['"])?(api[_-]?key|token|secret|password|passwd|session[_-]?id)(?:['"])?\s*[:=]\s*['"]?[^\s,'\"};]+['"]?"""
)
_KNOWN_TOKEN_RE = re.compile(
    r"\b(?:"
    r"sk-[A-Za-z0-9_\-]{12,}"
    r"|ghp_[A-Za-z0-9]{20,}"
    r"|AKIA[0-9A-Z]{16}"
    r"|AIza[0-9A-Za-z_\-]{30,}"
    r"|eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}"
    r")\b"
)
_PHONE_RE = re.compile(
    r"(?<![A-Za-z0-9\-/])"
    r"(?:"
    r"\+\d{1,3}[\s.\-]?\(?\d{2,4}\)?[\s.\-]?\d{3,4}[\s.\-]?\d{3,4}"
    r"|\(\d{3}\)[\s.\-]?\d{3}[\s.\-]?\d{4}"
    r"|\d{3}[\s.\-]\d{3}[\s.\-]\d{4}"
    r"|\d{10}"
    r")"
    r"(?![A-Za-z0-9\-/])"
)


def generate_operation_id() -> str:
    """Return a fresh correlation ID suitable for structured logs and error contracts."""
    return uuid.uuid4().hex[:16]


def get_operation_id() -> str:
    """Return the active operation ID, or 'none' if no operation context is active."""
    current = _operation_id_var.get()
    return current if current else _DEFAULT_OPERATION_ID


def _sanitize_operation_id(operation_id: str | None) -> str:
    if not operation_id:
        return generate_operation_id()
    cleaned = operation_id.strip()
    if not cleaned or len(cleaned) > _MAX_OPERATION_ID_LEN or not _SAFE_OP_ID_RE.match(cleaned):
        return generate_operation_id()
    return cleaned


@contextmanager
def operation_context(operation_id: str | None = None) -> Iterator[str]:
    """Bind a sanitized operation correlation ID for the duration of a context block."""
    op_id = _sanitize_operation_id(operation_id)
    token = _operation_id_var.set(op_id)
    try:
        yield op_id
    finally:
        _operation_id_var.reset(token)


def redact_text(value: str) -> str:
    """Mask emails, phone numbers, URL credentials, control chars, and secret/token patterns."""
    redacted = _CONTROL_CHAR_RE.sub(" ", value)
    redacted = _URL_CRED_RE.sub(rf"\1\2:{REDACTED_SECRET}@", redacted)
    redacted = _EMAIL_RE.sub(REDACTED_EMAIL, redacted)
    redacted = _AUTH_HEADER_RE.sub(rf"\1 {REDACTED_SECRET}", redacted)
    redacted = _KEY_VALUE_SECRET_RE.sub(rf"\1={REDACTED_SECRET}", redacted)
    redacted = _KNOWN_TOKEN_RE.sub(REDACTED_SECRET, redacted)
    redacted = _PHONE_RE.sub(REDACTED_PHONE, redacted)
    return redacted


def _redact_value(value: Any, *, _depth: int = 0) -> Any:
    if _depth > _MAX_REDACT_DEPTH:
        return "[TRUNCATED]"
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, (bytes, bytearray)):
        return REDACTED_VALUE
    if isinstance(value, Mapping):
        return {
            str(k): REDACTED_VALUE
            if str(k).lower() in BLOCKED_LOG_KEYS
            else _redact_value(v, _depth=_depth + 1)
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [_redact_value(item, _depth=_depth + 1) for item in value]
    if isinstance(value, tuple):
        return tuple(_redact_value(item, _depth=_depth + 1) for item in value)
    return value


class PIIRedactionFilter(logging.Filter):
    """Attach active operation_id and redact sensitive fields from log records."""

    def filter(self, record: logging.LogRecord) -> bool:
        if not getattr(record, "operation_id", None):
            record.operation_id = get_operation_id()

        # Format the message before redacting so `%s` arguments containing PII are also masked.
        try:
            rendered = record.getMessage()
        except Exception:
            rendered = str(record.msg)
        record.msg = redact_text(rendered)
        record.args = ()

        for key in list(record.__dict__.keys()):
            if key in _STANDARD_RECORD_ATTRS:
                continue
            if key.lower() in BLOCKED_LOG_KEYS:
                record.__dict__[key] = REDACTED_VALUE
            else:
                record.__dict__[key] = _redact_value(record.__dict__[key])
        return True


class JsonLogFormatter(logging.Formatter):
    """Format log records as single-line UTC JSON with sanitized extra fields."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "operation_id": getattr(record, "operation_id", None) or get_operation_id(),
            "message": redact_text(record.getMessage()),
        }

        extras: dict[str, Any] = {}
        for key, value in record.__dict__.items():
            if key in _STANDARD_RECORD_ATTRS:
                continue
            if key.lower() in BLOCKED_LOG_KEYS:
                extras[key] = REDACTED_VALUE
            else:
                extras[key] = _redact_value(value)
        if extras:
            payload["extra"] = extras

        if record.exc_info:
            exc_type = record.exc_info[0]
            payload["error_type"] = exc_type.__name__ if exc_type is not None else "UnknownError"

        return json.dumps(payload, default=str, ensure_ascii=True)


def _remove_managed_handlers(logger: logging.Logger) -> None:
    for handler in list(logger.handlers):
        if getattr(handler, _HANDLER_MARKER, False):
            logger.removeHandler(handler)
            handler.close()


def _validate_log_filename(log_dir: Path, log_filename: str) -> Path:
    if (
        not log_filename
        or Path(log_filename).name != log_filename
        or "/" in log_filename
        or "\\" in log_filename
    ):
        raise ValueError("log_filename must be a simple filename without path separators.")
    resolved_dir = log_dir.resolve()
    target = (resolved_dir / log_filename).resolve()
    if target.parent != resolved_dir:
        raise ValueError("Resolved log file path escapes log_dir.")
    return target


def configure_logging(
    *,
    level: str = "INFO",
    log_to_file: bool = False,
    log_dir: Path | None = None,
    log_filename: str = "careerpilot.log",
    logger_name: str = DEFAULT_LOGGER_NAME,
    stream: TextIO | None = None,
) -> logging.Logger:
    """Configure the application logger idempotently (safe across Streamlit reruns)."""
    normalized_level = level.strip().upper()
    if normalized_level not in _VALID_LOG_LEVELS:
        raise ValueError(f"Unsupported log level: {level!r}")

    log_file_path: Path | None = None
    if log_to_file:
        if log_dir is None:
            raise ValueError("log_dir must be provided when log_to_file is True.")
        log_file_path = _validate_log_filename(log_dir, log_filename)

    logger = logging.getLogger(logger_name)
    numeric_level = getattr(logging, normalized_level)
    logger.setLevel(numeric_level)
    logger.propagate = False

    _remove_managed_handlers(logger)

    redaction_filter = PIIRedactionFilter()
    formatter = JsonLogFormatter()

    console_handler = logging.StreamHandler(stream if stream is not None else sys.stdout)
    console_handler.setLevel(numeric_level)
    console_handler.setFormatter(formatter)
    console_handler.addFilter(redaction_filter)
    setattr(console_handler, _HANDLER_MARKER, True)
    logger.addHandler(console_handler)

    if log_file_path is not None:
        log_file_path.parent.mkdir(parents=True, exist_ok=True)
        file_handler = RotatingFileHandler(
            log_file_path,
            maxBytes=5_000_000,
            backupCount=3,
            encoding="utf-8",
        )
        file_handler.setLevel(numeric_level)
        file_handler.setFormatter(formatter)
        file_handler.addFilter(redaction_filter)
        setattr(file_handler, _HANDLER_MARKER, True)
        logger.addHandler(file_handler)

    return logger


def get_logger(name: str = DEFAULT_LOGGER_NAME) -> logging.Logger:
    """Return a child logger under the careerpilot namespace."""
    if name == DEFAULT_LOGGER_NAME or name.startswith(f"{DEFAULT_LOGGER_NAME}."):
        return logging.getLogger(name)
    return logging.getLogger(f"{DEFAULT_LOGGER_NAME}.{name}")
