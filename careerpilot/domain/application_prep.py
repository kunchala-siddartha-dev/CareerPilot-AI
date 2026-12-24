"""Pure-Python application package assembly and manual submission checklist models."""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum

from careerpilot.domain.improvements import (
    APPROVED_SUGGESTION_STATUSES,
    METRIC_PLACEHOLDER,
    ImprovementSuggestion,
)
from careerpilot.domain.jd_models import JobDescription
from careerpilot.domain.profile_models import FullCandidateProfile, clean_single_line
from careerpilot.foundation.exceptions import ValidationError

_SAFE_EXPORT_REF_RE = re.compile(r"^[0-9a-f]{32}\.docx$")


class SubmissionStatus(StrEnum):
    """Manual submission state for an exported application draft."""

    DRAFT = "draft"
    SUBMITTED_MANUALLY = "submitted_manually"


@dataclass(frozen=True, slots=True)
class ChecklistItem:
    """Single item in the candidate-led pre-submission review checklist."""

    item_id: str
    label: str
    guidance: str


OFFICIAL_SUBMISSION_CHECKLIST: tuple[ChecklistItem, ...] = (
    ChecklistItem(
        item_id="verify_contact",
        label="Verify contact details",
        guidance="Confirm your full name, email, phone, and location are accurate.",
    ),
    ChecklistItem(
        item_id="replace_placeholders",
        label=f"Resolve any '{METRIC_PLACEHOLDER}' placeholders",
        guidance=(
            "Replace placeholders with real, verifiable numbers—or remove the clause "
            "if no verified metric is available."
        ),
    ),
    ChecklistItem(
        item_id="verify_accuracy",
        label="Confirm factual accuracy",
        guidance="Double-check job titles, employers, dates, education, and listed skills.",
    ),
    ChecklistItem(
        item_id="final_visual_review",
        label="Inspect exported DOCX formatting",
        guidance="Open the downloaded .docx file in Word or LibreOffice before uploading.",
    ),
    ChecklistItem(
        item_id="submit_official_portal",
        label="Apply directly via the employer's official portal",
        guidance=(
            "CareerPilot AI never submits applications or stores employer passwords. "
            "Mark submitted here only after you complete submission yourself."
        ),
    ),
)


@dataclass(frozen=True, slots=True)
class ApplicationPackage:
    """Immutable snapshot of strictly approved candidate content for DOCX draft export."""

    candidate_profile: FullCandidateProfile
    job: JobDescription
    approved_suggestions: tuple[ImprovementSuggestion, ...]
    base_resume_text: str
    checklist: tuple[ChecklistItem, ...] = OFFICIAL_SUBMISSION_CHECKLIST

    def __post_init__(self) -> None:
        for suggestion in self.approved_suggestions:
            if suggestion.status not in APPROVED_SUGGESTION_STATUSES:
                raise ValidationError(
                    f"Unapproved suggestion {suggestion.suggestion_id} "
                    f"(status={suggestion.status.value}) cannot enter an application package.",
                    error_code="UNAPPROVED_SUGGESTION",
                    user_message=(
                        "Only accepted or edited suggestions may be included in an exported draft."
                    ),
                )


@dataclass(frozen=True, slots=True)
class ApplicationDraft:
    """Persisted metadata for an exported .docx draft and manual submission confirmation."""

    draft_id: str
    candidate_id: str
    job_id: str
    resume_id: str
    safe_export_ref: str
    approved_suggestion_ids: tuple[str, ...]
    submission_status: SubmissionStatus
    submitted_at: str | None
    created_at: str

    def __post_init__(self) -> None:
        for field_name in ("draft_id", "candidate_id", "job_id", "resume_id"):
            object.__setattr__(
                self,
                field_name,
                clean_single_line(getattr(self, field_name), field_name=field_name),
            )
        if not isinstance(self.safe_export_ref, str) or not _SAFE_EXPORT_REF_RE.match(
            self.safe_export_ref
        ):
            raise ValidationError(
                "Invalid safe_export_ref format.",
                error_code="INVALID_EXPORT_REF",
                user_message="The exported draft file reference is invalid.",
            )
        if not isinstance(self.submission_status, SubmissionStatus):
            try:
                parsed = SubmissionStatus(self.submission_status)
            except ValueError as exc:
                raise ValidationError(
                    f"Unsupported submission_status: {self.submission_status!r}.",
                    user_message="Invalid draft submission status.",
                    cause=exc,
                ) from exc
            object.__setattr__(self, "submission_status", parsed)
        object.__setattr__(
            self,
            "created_at",
            clean_single_line(self.created_at, field_name="created_at", max_length=64),
        )
        if self.submitted_at is not None:
            object.__setattr__(
                self,
                "submitted_at",
                clean_single_line(self.submitted_at, field_name="submitted_at", max_length=64),
            )
