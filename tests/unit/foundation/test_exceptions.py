"""Unit tests for typed exceptions and UI-safe error mapping."""

from __future__ import annotations

import pytest

from careerpilot.foundation import (
    CareerPilotError,
    ConfigurationError,
    DocumentProcessingError,
    ExternalProviderError,
    NotFoundError,
    SafeError,
    StorageError,
    ValidationError,
    operation_context,
    to_safe_error,
)


@pytest.mark.unit
@pytest.mark.parametrize(
    ("exc_cls", "expected_code"),
    [
        (ConfigurationError, "CONFIG_ERROR"),
        (ValidationError, "VALIDATION_ERROR"),
        (DocumentProcessingError, "DOCUMENT_PROCESSING_ERROR"),
        (StorageError, "STORAGE_ERROR"),
        (NotFoundError, "NOT_FOUND"),
        (ExternalProviderError, "EXTERNAL_PROVIDER_ERROR"),
    ],
)
def test_exception_subclasses_map_to_safe_error(
    exc_cls: type[CareerPilotError],
    expected_code: str,
) -> None:
    with operation_context("op-test-789"):
        exc = exc_cls(r"Internal failure at C:\secret\path\candidate.db")
        safe = to_safe_error(exc)

    assert isinstance(exc, CareerPilotError)
    assert isinstance(safe, SafeError)
    assert safe.error_code == expected_code
    assert safe.operation_id == "op-test-789"
    assert r"C:\secret\path" not in safe.user_message
    assert r"C:\secret\path" not in safe.corrective_action

    as_dict = safe.to_dict()
    assert set(as_dict.keys()) == {
        "error_code",
        "user_message",
        "corrective_action",
        "operation_id",
    }


@pytest.mark.security
def test_unexpected_exception_never_leaks_internal_details() -> None:
    raw_exc = RuntimeError(r"Traceback: failed reading C:\Users\alice\resume.pdf token=secret123")
    with operation_context("op-unexpected-1"):
        safe = to_safe_error(raw_exc)

    assert safe.error_code == "INTERNAL_ERROR"
    assert safe.operation_id == "op-unexpected-1"
    combined = f"{safe.user_message} {safe.corrective_action}"
    assert "Traceback" not in combined
    assert r"C:\Users\alice" not in combined
    assert "secret123" not in combined
    assert "RuntimeError" not in combined


@pytest.mark.unit
def test_custom_error_fields_and_whitespace_operation_id() -> None:
    cause = ValueError("internal detail")
    err = ValidationError(
        "bad email format",
        error_code="INVALID_EMAIL",
        user_message="Please enter a valid email address.",
        corrective_action="Check for typos and try again.",
        operation_id="   ",
        cause=cause,
    )
    assert err.operation_id != "none"
    assert err.operation_id.strip() != ""
    assert err.cause is cause

    safe = to_safe_error(err, operation_id="op-override-1")
    assert safe.error_code == "INVALID_EMAIL"
    assert safe.user_message == "Please enter a valid email address."
    assert safe.corrective_action == "Check for typos and try again."
    assert safe.operation_id == "op-override-1"


@pytest.mark.unit
def test_to_safe_error_generates_operation_id_without_context() -> None:
    safe = to_safe_error(OSError("disk full at /private/path"))
    assert safe.error_code == "INTERNAL_ERROR"
    assert safe.operation_id != "none"
    assert len(safe.operation_id) == 16
    assert "/private/path" not in safe.user_message
