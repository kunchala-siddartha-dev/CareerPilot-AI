"""Pure-Python resume document domain models and validation."""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum

from careerpilot.domain.profile_models import clean_single_line
from careerpilot.foundation.exceptions import ValidationError

ALLOWED_RESUME_EXTENSIONS: frozenset[str] = frozenset({".pdf", ".docx"})
MAX_RESUME_TEXT_LEN = 500_000
_SAFE_STORAGE_REF_RE = re.compile(r"^[0-9a-f]{32}\.(pdf|docx)$")


class ResumeStatus(StrEnum):
    """Lifecycle status of an ingested resume document."""

    PROCESSED = "processed"


@dataclass(frozen=True, slots=True)
class ExtractedDocument:
    """Validated plain-text extraction result produced from an uploaded file."""

    original_ext: str
    page_count: int
    extracted_text: str


@dataclass(frozen=True, slots=True)
class ResumeDocument:
    """Persisted metadata and extracted plain text for an uploaded candidate resume."""

    resume_id: str
    candidate_id: str
    safe_storage_ref: str
    original_ext: str
    file_size_bytes: int
    page_count: int
    extracted_text: str
    status: ResumeStatus
    created_at: str

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "resume_id",
            clean_single_line(self.resume_id, field_name="resume_id"),
        )
        object.__setattr__(
            self,
            "candidate_id",
            clean_single_line(self.candidate_id, field_name="candidate_id"),
        )
        if not isinstance(self.safe_storage_ref, str) or not _SAFE_STORAGE_REF_RE.match(
            self.safe_storage_ref
        ):
            raise ValidationError(
                "Invalid safe_storage_ref format.",
                error_code="INVALID_STORAGE_REF",
                user_message="The stored resume reference is invalid.",
            )
        ext = self.original_ext.strip().lower() if isinstance(self.original_ext, str) else ""
        if ext not in ALLOWED_RESUME_EXTENSIONS:
            raise ValidationError(
                f"Unsupported resume extension: {self.original_ext!r}.",
                error_code="UNSUPPORTED_FILE_TYPE",
                user_message="Only PDF (.pdf) and Word (.docx) resumes are supported.",
            )
        object.__setattr__(self, "original_ext", ext)
        if not isinstance(self.file_size_bytes, int) or self.file_size_bytes <= 0:
            raise ValidationError(
                "file_size_bytes must be a positive integer.",
                user_message="The uploaded resume file must not be empty.",
            )
        if not isinstance(self.page_count, int) or self.page_count < 0:
            raise ValidationError(
                "page_count must be a non-negative integer.",
                user_message="Invalid resume page count metadata.",
            )
        if (
            not isinstance(self.extracted_text, str)
            or len(self.extracted_text) > MAX_RESUME_TEXT_LEN
        ):
            raise ValidationError(
                "extracted_text exceeds maximum permitted length.",
                user_message="The extracted resume text exceeds the supported length limit.",
            )
        if not isinstance(self.status, ResumeStatus):
            try:
                parsed = ResumeStatus(self.status)
            except ValueError as exc:
                raise ValidationError(
                    f"Unsupported resume status: {self.status!r}.",
                    user_message="Invalid resume status metadata.",
                    cause=exc,
                ) from exc
            object.__setattr__(self, "status", parsed)
        object.__setattr__(
            self,
            "created_at",
            clean_single_line(self.created_at, field_name="created_at", max_length=64),
        )
