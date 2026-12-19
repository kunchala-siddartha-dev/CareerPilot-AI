"""Typed application exceptions and UI-safe error contract."""

from __future__ import annotations

from dataclasses import dataclass

from careerpilot.foundation.logging import generate_operation_id, get_operation_id

DEFAULT_INTERNAL_ERROR_CODE = "INTERNAL_ERROR"
DEFAULT_INTERNAL_USER_MESSAGE = "An unexpected error occurred while processing your request."
DEFAULT_INTERNAL_CORRECTIVE_ACTION = (
    "Try the action again. If the issue persists, review the application logs "
    "using the operation ID."
)


class CareerPilotError(Exception):
    """Base exception for all expected CareerPilot AI errors."""

    default_error_code: str = "APPLICATION_ERROR"
    default_user_message: str = "The application could not complete this request."
    default_corrective_action: str = "Review your input and try again."

    def __init__(
        self,
        message: str,
        *,
        error_code: str | None = None,
        user_message: str | None = None,
        corrective_action: str | None = None,
        operation_id: str | None = None,
        cause: BaseException | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.error_code = error_code or self.default_error_code
        self.user_message = user_message or self.default_user_message
        self.corrective_action = corrective_action or self.default_corrective_action
        cleaned_op_id = operation_id.strip() if operation_id else ""
        resolved_op_id = cleaned_op_id or get_operation_id()
        self.operation_id = resolved_op_id if resolved_op_id != "none" else generate_operation_id()
        self.cause = cause


class ConfigurationError(CareerPilotError):
    """Raised when configuration loading, validation, or runtime setup fails."""

    default_error_code = "CONFIG_ERROR"
    default_user_message = "Application configuration is invalid or incomplete."
    default_corrective_action = (
        "Check your .env file and environment variables against .env.example, then restart."
    )


class ValidationError(CareerPilotError):
    """Raised when user-provided input violates domain validation rules."""

    default_error_code = "VALIDATION_ERROR"
    default_user_message = "One or more provided values are invalid."
    default_corrective_action = "Correct the highlighted input values and submit again."


class DocumentProcessingError(CareerPilotError):
    """Raised when a resume or document fails security validation or text extraction."""

    default_error_code = "DOCUMENT_PROCESSING_ERROR"
    default_user_message = "The uploaded document could not be processed."
    default_corrective_action = (
        "Upload an unencrypted, text-based PDF or DOCX file within the configured "
        "size and page limits."
    )


class StorageError(CareerPilotError):
    """Raised when local database or file storage operations fail."""

    default_error_code = "STORAGE_ERROR"
    default_user_message = "Local data storage could not complete the operation."
    default_corrective_action = (
        "Verify DATA_DIR permissions and disk space, and avoid placing live SQLite "
        "files in OneDrive."
    )


class NotFoundError(CareerPilotError):
    """Raised when a requested record or artifact does not exist."""

    default_error_code = "NOT_FOUND"
    default_user_message = "The requested item was not found."
    default_corrective_action = "Refresh the view or confirm the item has not been deleted."


class ExternalProviderError(CareerPilotError):
    """Raised when an optional external provider integration fails."""

    default_error_code = "EXTERNAL_PROVIDER_ERROR"
    default_user_message = "An optional external service is currently unavailable."
    default_corrective_action = "Retry later or continue using local deterministic mode."


@dataclass(frozen=True, slots=True)
class SafeError:
    """Immutable, UI-safe error payload guaranteed free of stack traces and internal paths."""

    error_code: str
    user_message: str
    corrective_action: str
    operation_id: str

    def to_dict(self) -> dict[str, str]:
        """Serialize safe error fields for display or structured output."""
        return {
            "error_code": self.error_code,
            "user_message": self.user_message,
            "corrective_action": self.corrective_action,
            "operation_id": self.operation_id,
        }


def to_safe_error(exc: BaseException, *, operation_id: str | None = None) -> SafeError:
    """Convert any exception into a UI-safe error contract without leaking internal details."""
    if isinstance(exc, CareerPilotError):
        return SafeError(
            error_code=exc.error_code,
            user_message=exc.user_message,
            corrective_action=exc.corrective_action,
            operation_id=operation_id or exc.operation_id,
        )

    active_op_id = operation_id or get_operation_id()
    resolved_op_id = active_op_id if active_op_id != "none" else generate_operation_id()
    return SafeError(
        error_code=DEFAULT_INTERNAL_ERROR_CODE,
        user_message=DEFAULT_INTERNAL_USER_MESSAGE,
        corrective_action=DEFAULT_INTERNAL_CORRECTIVE_ACTION,
        operation_id=resolved_op_id,
    )
