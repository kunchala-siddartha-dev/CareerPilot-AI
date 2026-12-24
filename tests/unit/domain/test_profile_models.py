"""Unit tests for candidate profile domain models and validation rules."""

from __future__ import annotations

import pytest

from careerpilot.domain import (
    CandidateProfile,
    CandidateSkill,
    EducationRecord,
    ExperienceRecord,
    ProjectRecord,
    SkillSource,
    validate_date_order,
    validate_email,
    validate_phone,
)
from careerpilot.foundation.exceptions import ValidationError


@pytest.mark.unit
def test_profile_normalizes_whitespace_and_lowercases_email() -> None:
    profile = CandidateProfile(
        candidate_id=" cand-1 ",
        full_name="  Ada   Lovelace  ",
        email="  ADA.LOVELACE@Example.COM ",
        phone="  +1 (555) 234-5678  ",
        location="  London,   UK  ",
        created_at="2026-01-01T00:00:00+00:00",
        updated_at="2026-01-01T00:00:00+00:00",
    )
    assert profile.candidate_id == "cand-1"
    assert profile.full_name == "Ada Lovelace"
    assert profile.email == "ada.lovelace@example.com"
    assert profile.phone == "+1 (555) 234-5678"
    assert profile.location == "London, UK"


@pytest.mark.unit
@pytest.mark.parametrize(
    "bad_email",
    [
        "",
        "   ",
        "not-an-email",
        "missing@domain",
        "@example.com",
        "user@.example.com",
        "user.@example.com",
        "user..name@example.com",
        "user name@example.com",
        "a" * 245 + "@example.com",
    ],
)
def test_rejects_invalid_emails(bad_email: str) -> None:
    with pytest.raises(ValidationError):
        validate_email(bad_email)


@pytest.mark.unit
def test_phone_validation_allows_blank_and_rejects_invalid_digit_counts() -> None:
    assert validate_phone(None) is None
    assert validate_phone("   ") is None
    assert validate_phone("+91 98765 43210") == "+91 98765 43210"

    with pytest.raises(ValidationError):
        validate_phone("12345")

    with pytest.raises(ValidationError):
        validate_phone("1234567890123456")


@pytest.mark.unit
def test_education_and_experience_validate_dates_and_multiline_text() -> None:
    edu = EducationRecord(
        education_id="edu-1",
        candidate_id="cand-1",
        institution="  State   University ",
        qualification=" B.Sc. ",
        field=" Computer Science ",
        start_date="2020-08",
        end_date="2024-05-15",
        result="  3.9 GPA ",
    )
    assert edu.institution == "State University"
    assert edu.end_date == "2024-05-15"

    exp = ExperienceRecord(
        experience_id="exp-1",
        candidate_id="cand-1",
        employer="Acme Corp",
        title="Backend Engineer",
        start_date="2024-06-01",
        end_date=None,
        responsibilities="Built APIs.   \r\n\r\n\r\nMaintained SQLite.  ",
        achievements="Cut latency by 20%.\r\n",
    )
    assert exp.end_date is None
    assert exp.responsibilities == "Built APIs.\n\nMaintained SQLite."
    assert exp.achievements == "Cut latency by 20%."


@pytest.mark.unit
@pytest.mark.parametrize(
    ("start", "end"),
    [
        ("2024-06", "2024-05"),
        ("2024-06-15", "2024-06-14"),
        ("2025-01-01", "2024-12-31"),
    ],
)
def test_rejects_reversed_date_order(start: str, end: str) -> None:
    with pytest.raises(ValidationError):
        validate_date_order(start, end)


@pytest.mark.unit
def test_mixed_precision_same_month_date_order_is_allowed() -> None:
    validate_date_order("2024-03-15", "2024-03")
    validate_date_order("2024-03", "2024-03-01")


@pytest.mark.unit
@pytest.mark.parametrize("bad_date", ["", "2024", "2024-13", "2024-02-30", "01/02/2024", "1899-01"])
def test_rejects_invalid_iso_dates(bad_date: str) -> None:
    with pytest.raises(ValidationError):
        EducationRecord(
            education_id="edu-1",
            candidate_id="cand-1",
            institution="Uni",
            qualification="BS",
            field="CS",
            start_date=bad_date,
        )


@pytest.mark.unit
def test_project_deduplicates_technologies_and_requires_description() -> None:
    proj = ProjectRecord(
        project_id="proj-1",
        candidate_id="cand-1",
        name="  CareerPilot ",
        description=" Local-first tool. ",
        technologies=("Python", "python", "  SQLite  ", "", "Docker"),
        dates="  2026  ",
    )
    assert proj.technologies == ("Python", "SQLite", "Docker")
    assert proj.dates == "2026"

    with pytest.raises(ValidationError):
        ProjectRecord(
            project_id="proj-2",
            candidate_id="cand-1",
            name="Empty Desc",
            description="   ",
        )


@pytest.mark.unit
def test_candidate_skill_validates_source_enum() -> None:
    skill = CandidateSkill(
        skill_id="sk-1",
        candidate_id="cand-1",
        canonical_skill=" Python ",
        proficiency=" Intermediate ",
        source=SkillSource.PROFILE,
    )
    assert skill.canonical_skill == "Python"
    assert skill.proficiency == "Intermediate"

    with pytest.raises(ValidationError):
        CandidateSkill(
            skill_id="sk-2",
            candidate_id="cand-1",
            canonical_skill="Python",
            source="linkedin",  # type: ignore[arg-type]
        )


@pytest.mark.unit
def test_rejects_oversized_text_fields() -> None:
    with pytest.raises(ValidationError):
        CandidateProfile(
            candidate_id="cand-1",
            full_name="A" * 201,
            email="ada@example.com",
            phone=None,
            location=None,
            created_at="2026-01-01T00:00:00+00:00",
            updated_at="2026-01-01T00:00:00+00:00",
        )
