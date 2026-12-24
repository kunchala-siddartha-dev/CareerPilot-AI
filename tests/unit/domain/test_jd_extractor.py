"""Unit tests for JD normalization, validation, and deterministic requirement extraction."""

from __future__ import annotations

import pytest

from careerpilot.domain import (
    CATEGORY_EDUCATION,
    CATEGORY_EXPERIENCE,
    MAX_JD_TEXT_LEN,
    JDRequirementExtractor,
    normalize_jd_text,
)
from careerpilot.foundation.exceptions import ValidationError


@pytest.mark.unit
def test_normalize_jd_text_cleans_bullets_whitespace_and_control_chars() -> None:
    raw = "Role\x00 Title\r\n\r\n\r\n  •  Python   3\t\t\r\n▪\tPostgreSQL  \r\n"
    assert normalize_jd_text(raw) == "Role Title\n\n- Python 3\n- PostgreSQL"


@pytest.mark.unit
@pytest.mark.parametrize("bad_text", ["", "   \n\t  ", "\x00\x07  "])
def test_rejects_empty_or_whitespace_only_jd(bad_text: str) -> None:
    with pytest.raises(ValidationError) as exc_info:
        normalize_jd_text(bad_text)
    assert exc_info.value.error_code == "EMPTY_JD"


@pytest.mark.unit
def test_rejects_oversized_jd() -> None:
    with pytest.raises(ValidationError) as exc_info:
        normalize_jd_text("A" * (MAX_JD_TEXT_LEN + 1))
    assert exc_info.value.error_code == "JD_TOO_LONG"


@pytest.mark.unit
def test_extracts_skills_experience_and_education_deterministically() -> None:
    jd = """
    Senior Backend & Data Engineer
    • 3-5 years of Python experience building REST APIs and microservices
    • At least 2 years of experience with Postgres and K8s
    • Bachelor's degree in Computer Science or M.Sc. in Data Science
    • Strong familiarity with CI/CD, Terraform, and C++
    """
    extractor = JDRequirementExtractor()
    first = extractor.extract(jd)
    second = extractor.extract(jd)
    assert first == second
    assert extractor.dictionary_version == "1.0.0"

    by_criterion = {item.canonical_skill_or_criterion: item for item in first}

    assert "Python" in by_criterion
    assert by_criterion["PostgreSQL"].source_phrase == "Postgres"
    assert by_criterion["Kubernetes"].source_phrase == "K8s"
    assert by_criterion["REST APIs"].category == "Core Engineering"
    assert by_criterion["C++"].category == "Languages"

    assert "3-5 years experience" in by_criterion
    assert by_criterion["3-5 years experience"].category == CATEGORY_EXPERIENCE
    assert "2+ years experience" in by_criterion
    assert by_criterion["2+ years experience"].category == CATEGORY_EXPERIENCE

    assert "Bachelor's Degree" in by_criterion
    assert by_criterion["Bachelor's Degree"].category == CATEGORY_EDUCATION
    assert "Master's Degree" in by_criterion
    assert by_criterion["Master's Degree"].category == CATEGORY_EDUCATION


@pytest.mark.unit
def test_does_not_extract_unrelated_company_age_as_experience() -> None:
    jd = "Founded 15 years ago, we build cloud tools with Docker and AWS."
    extractor = JDRequirementExtractor()
    extracted = extractor.extract(jd)
    categories = {item.category for item in extracted}
    assert CATEGORY_EXPERIENCE not in categories
    names = {item.canonical_skill_or_criterion for item in extracted}
    assert names == {"Docker", "AWS"}


@pytest.mark.unit
def test_extracts_cloud_jd_and_preserves_zero_match_safely() -> None:
    jd_no_skills = "General office coordinator role supporting calendar scheduling."
    extractor = JDRequirementExtractor()
    assert extractor.extract(jd_no_skills) == ()
