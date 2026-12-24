"""Pure-Python candidate profile domain models and strict input validation."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from careerpilot.foundation.exceptions import ValidationError

MAX_SHORT_TEXT_LEN = 200
MAX_EMAIL_LEN = 254
MAX_PHONE_LEN = 40
MAX_PROFICIENCY_LEN = 60
MAX_DATES_TEXT_LEN = 120
MAX_LONG_TEXT_LEN = 10_000
MAX_TECHNOLOGY_LEN = 100
MAX_TECHNOLOGIES_COUNT = 100

_SINGLE_LINE_WS_RE = re.compile(r"\s+")
_NEWLINES_RE = re.compile(r"\r\n?|\n")
_MULTI_BLANK_LINES_RE = re.compile(r"\n{3,}")
_EMAIL_RE = re.compile(
    r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@"
    r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$"
)
_ISO_YEAR_MONTH_RE = re.compile(r"^(\d{4})-(\d{2})$")
_ISO_FULL_DATE_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")


class SkillSource(StrEnum):
    """Origin of a stored candidate skill entry."""

    PROFILE = "profile"
    RESUME = "resume"


def clean_single_line(
    value: str,
    *,
    field_name: str,
    required: bool = True,
    max_length: int = MAX_SHORT_TEXT_LEN,
) -> str:
    """Strip and collapse excess whitespace for single-line fields."""
    if not isinstance(value, str):
        raise ValidationError(
            f"{field_name} must be a string.",
            user_message=f"The '{field_name}' field must be text.",
        )
    cleaned = _SINGLE_LINE_WS_RE.sub(" ", value).strip()
    if required and not cleaned:
        raise ValidationError(
            f"{field_name} must not be empty.",
            user_message=f"The '{field_name}' field is required.",
        )
    if len(cleaned) > max_length:
        raise ValidationError(
            f"{field_name} exceeds maximum length of {max_length} characters.",
            user_message=f"The '{field_name}' field must be at most {max_length} characters.",
        )
    return cleaned


def clean_optional_single_line(
    value: str | None,
    *,
    field_name: str,
    max_length: int = MAX_SHORT_TEXT_LEN,
) -> str | None:
    """Clean an optional single-line string, converting blank text to None."""
    if value is None:
        return None
    cleaned = clean_single_line(value, field_name=field_name, required=False, max_length=max_length)
    return cleaned or None


def clean_multiline(
    value: str,
    *,
    field_name: str,
    required: bool = False,
    max_length: int = MAX_LONG_TEXT_LEN,
) -> str:
    """Normalize line endings and trailing line spaces while keeping intentional structure."""
    if not isinstance(value, str):
        raise ValidationError(
            f"{field_name} must be a string.",
            user_message=f"The '{field_name}' field must be text.",
        )
    normalized = _NEWLINES_RE.sub("\n", value)
    lines = [line.rstrip() for line in normalized.split("\n")]
    joined = _MULTI_BLANK_LINES_RE.sub("\n\n", "\n".join(lines)).strip()
    if required and not joined:
        raise ValidationError(
            f"{field_name} must not be empty.",
            user_message=f"The '{field_name}' field is required.",
        )
    if len(joined) > max_length:
        raise ValidationError(
            f"{field_name} exceeds maximum length of {max_length} characters.",
            user_message=f"The '{field_name}' field must be at most {max_length} characters.",
        )
    return joined


def clean_technologies(technologies: tuple[str, ...] | list[str]) -> tuple[str, ...]:
    """Validate, trim, and deduplicate (preserving order) project technology entries."""
    if not isinstance(technologies, (tuple, list)):
        raise ValidationError(
            "technologies must be a list or tuple of strings.",
            user_message="Project technologies must be provided as a list of items.",
        )
    if len(technologies) > MAX_TECHNOLOGIES_COUNT:
        raise ValidationError(
            f"technologies exceeds maximum count of {MAX_TECHNOLOGIES_COUNT}.",
            user_message=f"List at most {MAX_TECHNOLOGIES_COUNT} technologies per project.",
        )

    result: list[str] = []
    seen_casefold: set[str] = set()
    for raw_item in technologies:
        item = clean_single_line(
            raw_item,
            field_name="technology",
            required=False,
            max_length=MAX_TECHNOLOGY_LEN,
        )
        if not item:
            continue
        key = item.casefold()
        if key not in seen_casefold:
            seen_casefold.add(key)
            result.append(item)
    return tuple(result)


def validate_email(value: str) -> str:
    """Validate and normalize an email address (trimmed and lowercased)."""
    cleaned = clean_single_line(value, field_name="email", required=True, max_length=MAX_EMAIL_LEN)
    if (
        ".." in cleaned
        or cleaned.startswith(".")
        or ".@" in cleaned
        or "@." in cleaned
        or not _EMAIL_RE.match(cleaned)
    ):
        raise ValidationError(
            "Invalid email address format.",
            user_message="Enter a valid email address (for example, name@example.com).",
        )
    return cleaned.lower()


def validate_phone(value: str | None) -> str | None:
    """Validate an optional phone string (length/whitespace sanitized, flexible formatting)."""
    cleaned = clean_optional_single_line(value, field_name="phone", max_length=MAX_PHONE_LEN)
    if cleaned is None:
        return None
    digits = sum(ch.isdigit() for ch in cleaned)
    if digits < 7 or digits > 15:
        raise ValidationError(
            "Phone number must contain between 7 and 15 digits.",
            user_message="Enter a valid phone number (7 to 15 digits) or leave it blank.",
        )
    return cleaned


def _parse_iso_date_parts(value: str, *, field_name: str) -> tuple[int, int, int | None]:
    ym_match = _ISO_YEAR_MONTH_RE.match(value)
    if ym_match:
        year = int(ym_match.group(1))
        month = int(ym_match.group(2))
        if year < 1900 or year > 2100 or month < 1 or month > 12:
            raise ValidationError(
                f"{field_name} has out-of-range year or month.",
                user_message=f"Enter a valid '{field_name}' in YYYY-MM or YYYY-MM-DD format.",
            )
        return (year, month, None)

    ymd_match = _ISO_FULL_DATE_RE.match(value)
    if ymd_match:
        try:
            parsed = date.fromisoformat(value)
        except ValueError as exc:
            raise ValidationError(
                f"{field_name} is not a valid calendar date.",
                user_message=f"Enter a valid '{field_name}' in YYYY-MM or YYYY-MM-DD format.",
                cause=exc,
            ) from exc
        if parsed.year < 1900 or parsed.year > 2100:
            raise ValidationError(
                f"{field_name} year is out of supported range (1900-2100).",
                user_message=f"Enter a valid '{field_name}' year between 1900 and 2100.",
            )
        return (parsed.year, parsed.month, parsed.day)

    raise ValidationError(
        f"{field_name} must use YYYY-MM or YYYY-MM-DD format.",
        user_message=f"Enter '{field_name}' in YYYY-MM or YYYY-MM-DD format.",
    )


def validate_iso_date(value: str, *, field_name: str) -> str:
    """Validate a required ISO date string (YYYY-MM or YYYY-MM-DD)."""
    cleaned = clean_single_line(value, field_name=field_name, required=True, max_length=10)
    _parse_iso_date_parts(cleaned, field_name=field_name)
    return cleaned


def validate_optional_iso_date(value: str | None, *, field_name: str) -> str | None:
    """Validate an optional ISO date string, converting blank values to None."""
    cleaned = clean_optional_single_line(value, field_name=field_name, max_length=10)
    if cleaned is None:
        return None
    _parse_iso_date_parts(cleaned, field_name=field_name)
    return cleaned


def validate_date_order(start_date: str, end_date: str | None) -> None:
    """Ensure start_date <= end_date when end_date is provided.

    Compares at month precision if either value omits the day component.
    """
    if end_date is None:
        return
    sy, sm, sd = _parse_iso_date_parts(start_date, field_name="start_date")
    ey, em, ed = _parse_iso_date_parts(end_date, field_name="end_date")
    if sd is None or ed is None:
        if (sy, sm) > (ey, em):
            raise ValidationError(
                "start_date must not be later than end_date.",
                user_message="Start date must be on or before the end date.",
            )
    elif (sy, sm, sd) > (ey, em, ed):
        raise ValidationError(
            "start_date must not be later than end_date.",
            user_message="Start date must be on or before the end date.",
        )


@dataclass(frozen=True, slots=True)
class CandidateProfile:
    """Core structured candidate identity record stored locally."""

    candidate_id: str
    full_name: str
    email: str
    phone: str | None
    location: str | None
    created_at: str
    updated_at: str

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "candidate_id",
            clean_single_line(self.candidate_id, field_name="candidate_id"),
        )
        object.__setattr__(
            self,
            "full_name",
            clean_single_line(self.full_name, field_name="full_name"),
        )
        object.__setattr__(self, "email", validate_email(self.email))
        object.__setattr__(self, "phone", validate_phone(self.phone))
        object.__setattr__(
            self,
            "location",
            clean_optional_single_line(self.location, field_name="location"),
        )
        object.__setattr__(
            self,
            "created_at",
            clean_single_line(self.created_at, field_name="created_at", max_length=64),
        )
        object.__setattr__(
            self,
            "updated_at",
            clean_single_line(self.updated_at, field_name="updated_at", max_length=64),
        )


@dataclass(frozen=True, slots=True)
class EducationRecord:
    """Candidate academic qualification entry."""

    education_id: str
    candidate_id: str
    institution: str
    qualification: str
    field: str
    start_date: str
    end_date: str | None = None
    result: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "education_id",
            clean_single_line(self.education_id, field_name="education_id"),
        )
        object.__setattr__(
            self,
            "candidate_id",
            clean_single_line(self.candidate_id, field_name="candidate_id"),
        )
        object.__setattr__(
            self,
            "institution",
            clean_single_line(self.institution, field_name="institution"),
        )
        object.__setattr__(
            self,
            "qualification",
            clean_single_line(self.qualification, field_name="qualification"),
        )
        object.__setattr__(
            self,
            "field",
            clean_single_line(self.field, field_name="field"),
        )
        start = validate_iso_date(self.start_date, field_name="start_date")
        end = validate_optional_iso_date(self.end_date, field_name="end_date")
        validate_date_order(start, end)
        object.__setattr__(self, "start_date", start)
        object.__setattr__(self, "end_date", end)
        object.__setattr__(
            self,
            "result",
            clean_optional_single_line(self.result, field_name="result", max_length=120),
        )


@dataclass(frozen=True, slots=True)
class ExperienceRecord:
    """Candidate employment or internship experience entry."""

    experience_id: str
    candidate_id: str
    employer: str
    title: str
    start_date: str
    end_date: str | None = None
    responsibilities: str = ""
    achievements: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "experience_id",
            clean_single_line(self.experience_id, field_name="experience_id"),
        )
        object.__setattr__(
            self,
            "candidate_id",
            clean_single_line(self.candidate_id, field_name="candidate_id"),
        )
        object.__setattr__(
            self,
            "employer",
            clean_single_line(self.employer, field_name="employer"),
        )
        object.__setattr__(
            self,
            "title",
            clean_single_line(self.title, field_name="title"),
        )
        start = validate_iso_date(self.start_date, field_name="start_date")
        end = validate_optional_iso_date(self.end_date, field_name="end_date")
        validate_date_order(start, end)
        object.__setattr__(self, "start_date", start)
        object.__setattr__(self, "end_date", end)
        object.__setattr__(
            self,
            "responsibilities",
            clean_multiline(self.responsibilities, field_name="responsibilities"),
        )
        object.__setattr__(
            self,
            "achievements",
            clean_multiline(self.achievements, field_name="achievements"),
        )


@dataclass(frozen=True, slots=True)
class ProjectRecord:
    """Candidate software, data, or technical project evidence entry."""

    project_id: str
    candidate_id: str
    name: str
    description: str
    technologies: tuple[str, ...] = ()
    dates: str | None = None
    evidence_notes: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "project_id",
            clean_single_line(self.project_id, field_name="project_id"),
        )
        object.__setattr__(
            self,
            "candidate_id",
            clean_single_line(self.candidate_id, field_name="candidate_id"),
        )
        object.__setattr__(
            self,
            "name",
            clean_single_line(self.name, field_name="name"),
        )
        object.__setattr__(
            self,
            "description",
            clean_multiline(self.description, field_name="description", required=True),
        )
        object.__setattr__(self, "technologies", clean_technologies(self.technologies))
        object.__setattr__(
            self,
            "dates",
            clean_optional_single_line(
                self.dates, field_name="dates", max_length=MAX_DATES_TEXT_LEN
            ),
        )
        object.__setattr__(
            self,
            "evidence_notes",
            clean_multiline(self.evidence_notes, field_name="evidence_notes"),
        )


@dataclass(frozen=True, slots=True)
class CandidateSkill:
    """Structured skill associated with a candidate profile or extracted resume."""

    skill_id: str
    candidate_id: str
    canonical_skill: str
    proficiency: str | None = None
    source: SkillSource = SkillSource.PROFILE

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "skill_id",
            clean_single_line(self.skill_id, field_name="skill_id"),
        )
        object.__setattr__(
            self,
            "candidate_id",
            clean_single_line(self.candidate_id, field_name="candidate_id"),
        )
        object.__setattr__(
            self,
            "canonical_skill",
            clean_single_line(self.canonical_skill, field_name="canonical_skill"),
        )
        object.__setattr__(
            self,
            "proficiency",
            clean_optional_single_line(
                self.proficiency,
                field_name="proficiency",
                max_length=MAX_PROFICIENCY_LEN,
            ),
        )
        if not isinstance(self.source, SkillSource):
            try:
                parsed_source = SkillSource(self.source)
            except ValueError as exc:
                raise ValidationError(
                    f"Unsupported skill source: {self.source!r}.",
                    user_message="Skill source must be either 'profile' or 'resume'.",
                    cause=exc,
                ) from exc
            object.__setattr__(self, "source", parsed_source)


@dataclass(frozen=True, slots=True)
class FullCandidateProfile:
    """Complete aggregated candidate profile with all child evidence records."""

    profile: CandidateProfile
    education: tuple[EducationRecord, ...] = ()
    experience: tuple[ExperienceRecord, ...] = ()
    projects: tuple[ProjectRecord, ...] = ()
    skills: tuple[CandidateSkill, ...] = ()
