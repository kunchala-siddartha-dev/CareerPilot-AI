"""Unit tests for idempotent, PII-safe structured JSON logging."""

from __future__ import annotations

import io
import json
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from careerpilot.foundation import (
    REDACTED_EMAIL,
    REDACTED_PHONE,
    REDACTED_SECRET,
    REDACTED_VALUE,
    JsonLogFormatter,
    configure_logging,
    get_logger,
    get_operation_id,
    operation_context,
    redact_text,
)


@pytest.mark.unit
def test_configure_logging_is_idempotent() -> None:
    stream = io.StringIO()
    logger_name = "careerpilot.test_idempotent"

    logger = configure_logging(level="INFO", logger_name=logger_name, stream=stream)
    for _ in range(10):
        logger = configure_logging(level="INFO", logger_name=logger_name, stream=stream)

    assert len(logger.handlers) == 1
    assert logger.propagate is False

    logger.info("hello world")
    lines = [line for line in stream.getvalue().splitlines() if line.strip()]
    assert len(lines) == 1


@pytest.mark.unit
def test_structured_json_output_and_operation_context() -> None:
    stream = io.StringIO()
    logger_name = "careerpilot.test_json"
    configure_logging(level="INFO", logger_name=logger_name, stream=stream)
    logger = get_logger(logger_name)

    assert get_operation_id() == "none"

    with operation_context("op-outer-123") as outer_id:
        assert outer_id == "op-outer-123"
        logger.info("outer step", extra={"step": "start"})
        with operation_context("op-inner-456"):
            logger.info("inner step")
        logger.info("back to outer")

    assert get_operation_id() == "none"

    records = [json.loads(line) for line in stream.getvalue().splitlines() if line.strip()]
    assert len(records) == 3
    assert records[0]["operation_id"] == "op-outer-123"
    assert records[0]["extra"]["step"] == "start"
    assert records[1]["operation_id"] == "op-inner-456"
    assert records[2]["operation_id"] == "op-outer-123"
    for record in records:
        assert {"timestamp", "level", "logger", "operation_id", "message"} <= record.keys()


@pytest.mark.security
def test_pii_and_secrets_redacted_in_formatted_args_and_extras() -> None:
    stream = io.StringIO()
    logger_name = "careerpilot.test_pii"
    configure_logging(level="INFO", logger_name=logger_name, stream=stream)
    logger = get_logger(logger_name)

    logger.info(
        "Contact %s phone %s auth Bearer supersecrettoken12345 api_key=my_secret_key",
        "alice.smith@example.com",
        "+1 (555) 123-4567",
        extra={
            "email": "bob@example.org",
            "resume_text": "Confidential resume body",
            "password": "hunter2",
            "session_id": "sess_abc123",
            "nested": {"phone": "9876543210", "safe_flag": True},
        },
    )

    raw = stream.getvalue()
    parsed = json.loads(raw.strip())

    # No sensitive literal appears anywhere in output
    for leaked in (
        "alice.smith@example.com",
        "555) 123-4567",
        "supersecrettoken12345",
        "my_secret_key",
        "bob@example.org",
        "Confidential resume body",
        "hunter2",
        "sess_abc123",
        "9876543210",
    ):
        assert leaked not in raw

    assert REDACTED_EMAIL in parsed["message"]
    assert REDACTED_PHONE in parsed["message"]
    assert REDACTED_SECRET in parsed["message"]
    assert parsed["extra"]["email"] == REDACTED_VALUE
    assert parsed["extra"]["resume_text"] == REDACTED_VALUE
    assert parsed["extra"]["password"] == REDACTED_VALUE
    assert parsed["extra"]["session_id"] == REDACTED_VALUE
    assert parsed["extra"]["nested"]["phone"] == REDACTED_VALUE
    assert parsed["extra"]["nested"]["safe_flag"] is True


@pytest.mark.unit
def test_redact_text_preserves_timestamps_and_uuids() -> None:
    sample = "ts=2026-12-19T17:15:00+00:00 id=550e8400-e29b-41d4-a716-446655440000"
    assert redact_text(sample) == sample


@pytest.mark.unit
def test_file_logging_writes_and_reconfigures_cleanly(tmp_path: Path) -> None:
    stream = io.StringIO()
    logger_name = "careerpilot.test_file"
    log_dir = tmp_path / "logs"

    logger = configure_logging(
        level="INFO",
        log_to_file=True,
        log_dir=log_dir,
        logger_name=logger_name,
        stream=stream,
    )
    assert len(logger.handlers) == 2
    logger.info("persisted event")

    log_file = log_dir / "careerpilot.log"
    assert log_file.is_file()
    record = json.loads(log_file.read_text(encoding="utf-8").strip())
    assert record["message"] == "persisted event"

    # Reconfigure cleanly to release file handle (important on Windows)
    logger = configure_logging(
        level="INFO",
        log_to_file=False,
        logger_name=logger_name,
        stream=stream,
    )
    assert len(logger.handlers) == 1
    assert isinstance(logger.handlers[0], logging.StreamHandler)


@pytest.mark.unit
def test_get_logger_prefixes_namespace() -> None:
    child = get_logger("services.profile")
    assert child.name == "careerpilot.services.profile"
    already_prefixed = get_logger("careerpilot.domain.skills")
    assert already_prefixed.name == "careerpilot.domain.skills"


@pytest.mark.unit
def test_configure_logging_validation_preserves_existing_handlers(tmp_path: Path) -> None:
    stream = io.StringIO()
    logger_name = "careerpilot.test_preserve"
    logger = configure_logging(level="INFO", logger_name=logger_name, stream=stream)
    assert len(logger.handlers) == 1

    with pytest.raises(ValueError, match="Unsupported log level"):
        configure_logging(level="BOGUS", logger_name=logger_name, stream=stream)
    assert len(logger.handlers) == 1

    with pytest.raises(ValueError, match="log_dir must be provided"):
        configure_logging(level="INFO", log_to_file=True, logger_name=logger_name, stream=stream)
    assert len(logger.handlers) == 1

    for bad_name in ("../evil.log", "sub/evil.log", r"sub\evil.log", ""):
        with pytest.raises(ValueError, match="log_filename"):
            configure_logging(
                level="INFO",
                log_to_file=True,
                log_dir=tmp_path / "logs",
                log_filename=bad_name,
                logger_name=logger_name,
                stream=stream,
            )
    assert len(logger.handlers) == 1


@pytest.mark.security
def test_operation_context_sanitizes_malicious_ids() -> None:
    for bad_id in (None, "   ", "bad\nid\rinjection", "x" * 100, "op with spaces"):
        with operation_context(bad_id) as active:
            assert active != bad_id
            assert "\n" not in active
            assert "\r" not in active
            assert len(active) <= 64
    assert get_operation_id() == "none"


@pytest.mark.security
def test_redact_text_catches_extended_secrets_urls_and_control_chars() -> None:
    samples = {
        "json_key": ('{"api_key": "topsecret999"}', "topsecret999"),
        "basic_auth": ("Authorization: Basic dXNlcjpwYXNzd29yZA==", "dXNlcjpwYXNzd29yZA=="),
        "url_creds": ("https://alice:hunter2@db.example.com/app", "hunter2"),
        "openai_sk": ("key sk-1234567890abcdefXYZ", "sk-1234567890abcdefXYZ"),
        "github_pat": ("tok ghp_1234567890abcdefghij1234", "ghp_1234567890abcdefghij1234"),
        "aws_key": ("aws AKIA1234567890ABCDEF", "AKIA1234567890ABCDEF"),
        "google_key": (
            "g AIzaSyA1234567890abcdefghijklmnopqr",
            "AIzaSyA1234567890abcdefghijklmnopqr",
        ),
        "jwt": (
            "jwt eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTYifQ.sig_abcdef123456",
            "eyJhbGciOiJIUzI1NiJ9",
        ),
        "crlf": ("line1\r\nFAKE_LOG_LEVEL=ERROR\x1b[31m", "\r"),
    }
    for name, (raw, secret) in samples.items():
        cleaned = redact_text(raw)
        assert secret not in cleaned, f"Leak detected in {name}: {cleaned}"


@pytest.mark.security
def test_logging_handles_dict_formatting_bad_args_bytes_cycles_and_exc_info() -> None:
    stream = io.StringIO()
    logger_name = "careerpilot.test_edge_cases"
    configure_logging(level="INFO", logger_name=logger_name, stream=stream)
    logger = get_logger(logger_name)

    cyclic: dict[str, object] = {"ok": "value"}
    cyclic["self"] = cyclic

    logger.info("hi %(email)s", {"email": "dictfmt@example.com"})
    logger.info("bad %s format %d", "only_one_arg")
    logger.info(
        "structured",
        extra={
            "EMAIL": "upper@example.com",
            "raw_bytes": b"secret@example.com",
            "items": ["alice@example.com", ("9876543210",)],
            "cyclic": cyclic,
        },
    )
    try:
        raise RuntimeError("sensitive@example.com secret=do_not_leak")
    except RuntimeError:
        logger.error("operation failed", exc_info=True)

    raw = stream.getvalue()
    assert "dictfmt@example.com" not in raw
    assert "upper@example.com" not in raw
    assert "secret@example.com" not in raw
    assert "alice@example.com" not in raw
    assert "9876543210" not in raw
    assert "sensitive@example.com" not in raw
    assert "do_not_leak" not in raw

    records = [json.loads(line) for line in raw.splitlines() if line.strip()]
    assert len(records) == 4
    assert records[2]["extra"]["EMAIL"] == REDACTED_VALUE
    assert records[2]["extra"]["raw_bytes"] == REDACTED_VALUE
    assert records[2]["extra"]["items"][0] == REDACTED_EMAIL
    assert records[2]["extra"]["items"][1][0] == REDACTED_PHONE
    assert "[TRUNCATED]" in json.dumps(records[2]["extra"]["cyclic"])
    assert records[3]["error_type"] == "RuntimeError"


@pytest.mark.security
def test_json_formatter_redacts_even_without_filter() -> None:
    formatter = JsonLogFormatter()
    record = logging.LogRecord(
        name="careerpilot.raw",
        level=logging.INFO,
        pathname="x.py",
        lineno=1,
        msg="leak alice@example.com",
        args=(),
        exc_info=None,
    )
    record.password = "secret_pw"
    formatted = formatter.format(record)
    assert "alice@example.com" not in formatted
    assert "secret_pw" not in formatted
    assert json.loads(formatted)["extra"]["password"] == REDACTED_VALUE


@pytest.mark.security
def test_redact_text_handles_large_adversarial_input_quickly() -> None:
    payload = ("a" * 500 + " api_key: " + "x" * 200 + " " + "1" * 9 + " ") * 70
    start = time.perf_counter()
    redact_text(payload)
    elapsed = time.perf_counter() - start
    assert elapsed < 1.0


@pytest.mark.unit
def test_operation_context_isolated_across_threads() -> None:
    def _worker(op_id: str) -> str:
        with operation_context(op_id):
            return get_operation_id()

    with ThreadPoolExecutor(max_workers=4) as executor:
        ids = [f"worker-{i}" for i in range(8)]
        results = list(executor.map(_worker, ids))
    assert results == ids
    assert get_operation_id() == "none"
