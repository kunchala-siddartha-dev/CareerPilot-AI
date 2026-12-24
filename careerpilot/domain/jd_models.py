"""Pure-Python job description domain models, sanitization, and validation."""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum

from careerpilot.domain.profile_models import (
    clean_optional_single_line,
    clean_single_line,
)
from careerpilot.domain.skill_vocab import SkillCategory
from careerpilot.foundation.exceptions import ValidationError

MAX_JD_TEXT_LEN = 50_000
MAX_CRITERION_LEN = 200
MAX_SOURCE_PHRASE_LEN = 500

CATEGORY_EXPERIENCE = "Experience"
CATEGORY_EDUCATION = "Education"
CATEGORY_OTHER = "Other"

ALLOWED_REQUIREMENT_CATEGORIES: frozenset[str] = frozenset(
    {
        *(cat.value for cat in SkillCategory),
        CATEGORY_EXPERIENCE,
        CATEGORY_EDUCATION,
        CATEGORY_OTHER,
    }
)

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_NEWLINES_RE = re.compile(r"\r\n?|\n")
_LEADING_BULLET_RE = re.compile(r"^\s*[\u2022\u00b7\u25aa\u25e6\u2023\u2043\u2219]+\s*")
_HORIZONTAL_WS_RE = re.compile(r"[ \t]+")
_MULTI_BLANK_LINES_RE = re.compile(r"\n{3,}")


class ReviewState(StrEnum):
    """Candidate review status of an extracted or user-added job requirement."""

    DETECTED = "detected"
    CONFIRMED = "confirmed"
    REMOVED = "removed"
    USER_ADDED = "user_added"


def normalize_jd_text(raw_text: str) -> str:
    """Validate and normalize untrusted job description text as inert plain data.

    Strips unsafe control characters, normalizes line endings and Unicode bullets,
    and collapses redundant whitespace without altering semantic meaning.
    """
    if not isinstance(raw_text, str):
        raise ValidationError(
            "Job description text must be a string.",
            user_message="Paste job description content as plain text.",
        )

    if len(raw_text) > MAX_JD_TEXT_LEN:
        raise ValidationError(
            f"Job description length {len(raw_text)} exceeds limit of {MAX_JD_TEXT_LEN} chars.",
            error_code="JD_TOO_LONG",
            user_message=(
                f"Job description text exceeds the maximum limit of {MAX_JD_TEXT_LEN:,} characters."
            ),
            corrective_action="Paste a shorter job description within the character limit.",
        )

    sanitized = _CONTROL_CHARS_RE.sub("", raw_text)
    sanitized = _NEWLINES_RE.sub("\n", sanitized)

    lines: list[str] = []
    for line in sanitized.split("\n"):
        cleaned = _LEADING_BULLET_RE.sub("- ", line)
        cleaned = _HORIZONTAL_WS_RE.sub(" ", cleaned).strip()
        lines.append(cleaned)

    normalized = _MULTI_BLANK_LINES_RE.sub("\n\n", "\n".join(lines)).strip()
    if not normalized:
        raise ValidationError(
            "Job description text must not be empty or whitespace-only.",
            error_code="EMPTY_JD",
            user_message="Paste a non-empty job description to analyze.",
            corrective_action="Copy the role description text and paste it into the input box.",
        )
    return normalized


def validate_requirement_category(category: str) -> str:
    """Validate requirement category against the approved skill and criterion categories."""
    cleaned = clean_single_line(category, field_name="category", required=True, max_length=60)
    if cleaned not in ALLOWED_REQUIREMENT_CATEGORIES:
        raise ValidationError(
            f"Unsupported requirement category: {cleaned!r}.",
            error_code="INVALID_REQUIREMENT_CATEGORY",
            user_message="Select a valid requirement category.",
            corrective_action=(
                "Use one of: " + ", ".join(sorted(ALLOWED_REQUIREMENT_CATEGORIES)) + "."
            ),
        )
    return cleaned


@dataclass(frozen=True, slots=True)
class JobDescription:
    """Stored pasted job description treated strictly as untrusted inert data."""

    job_id: str
    title: str | None
    company: str | None
    raw_text: str
    normalized_text: str
    created_at: str

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "job_id",
            clean_single_line(self.job_id, field_name="job_id"),
        )
        object.__setattr__(
            self,
            "title",
            clean_optional_single_line(self.title, field_name="title"),
        )
        object.__setattr__(
            self,
            "company",
            clean_optional_single_line(self.company, field_name="company"),
        )
        if not isinstance(self.raw_text, str) or not self.raw_text.strip():
            raise ValidationError(
                "raw_text must not be empty.",
                error_code="EMPTY_JD",
                user_message="Job description text must not be empty.",
            )
        if len(self.raw_text) > MAX_JD_TEXT_LEN:
            raise ValidationError(
                f"raw_text exceeds limit of {MAX_JD_TEXT_LEN} chars.",
                error_code="JD_TOO_LONG",
                user_message=(
                    f"Job description text exceeds the {MAX_JD_TEXT_LEN:,} character limit."
                ),
            )
        object.__setattr__(
            self,
            "normalized_text",
            normalize_jd_text(self.normalized_text),
        )
        object.__setattr__(
            self,
            "created_at",
            clean_single_line(self.created_at, field_name="created_at", max_length=64),
        )


@dataclass(frozen=True, slots=True)
class JobRequirement:
    """Individual reviewable role requirement extracted from or added to a job description."""

    requirement_id: str
    job_id: str
    canonical_skill_or_criterion: str
    source_phrase: str
    category: str
    review_state: ReviewState = ReviewState.DETECTED

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "requirement_id",
            clean_single_line(self.requirement_id, field_name="requirement_id"),
        )
        object.__setattr__(
            self,
            "job_id",
            clean_single_line(self.job_id, field_name="job_id"),
        )
        object.__setattr__(
            self,
            "canonical_skill_or_criterion",
            clean_single_line(
                self.canonical_skill_or_criterion,
                field_name="canonical_skill_or_criterion",
                max_length=MAX_CRITERION_LEN,
            ),
        )
        object.__setattr__(
            self,
            "source_phrase",
            clean_single_line(
                self.source_phrase,
                field_name="source_phrase",
                max_length=MAX_SOURCE_PHRASE_LEN,
            ),
        )
        object.__setattr__(
            self,
            "category",
            validate_requirement_category(self.category),
        )
        if not isinstance(self.review_state, ReviewState):
            try:
                parsed = ReviewState(self.review_state)
            except ValueError as exc:
                raise ValidationError(
                    f"Unsupported review_state: {self.review_state!r}.",
                    user_message="Invalid requirement review state.",
                    cause=exc,
                ) from exc
            object.__setattr__(self, "review_state", parsed)


@dataclass(frozen=True, slots=True)
class JobDescriptionWithRequirements:
    """Aggregated job description and its reviewable requirements."""

    job: JobDescription
    requirements: tuple[JobRequirement, ...] = ()

    @property
    def active_requirements(self) -> tuple[JobRequirement, ...]:
        """Return requirements that have not been marked as removed."""
        return tuple(
            req for req in self.requirements if req.review_state is not ReviewState.REMOVED
        )
