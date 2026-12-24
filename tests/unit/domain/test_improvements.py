"""Unit tests for ResumeImprovementEngine and anti-fabrication controls."""

from __future__ import annotations

import re

import pytest

from careerpilot.domain import (
    METRIC_PLACEHOLDER,
    CandidateProfile,
    CandidateSkill,
    ExperienceRecord,
    FullCandidateProfile,
    GapAnalyzer,
    ImprovementSuggestion,
    JobDescription,
    JobDescriptionWithRequirements,
    JobRequirement,
    MatchingEngine,
    ProjectRecord,
    ResumeDocument,
    ResumeImprovementEngine,
    ResumeStatus,
    ReviewState,
    SkillSource,
    SuggestionStatus,
)
from careerpilot.foundation.exceptions import ValidationError


@pytest.mark.unit
def test_anti_fabrication_evidence_links_and_metric_placeholders() -> None:
    profile = FullCandidateProfile(
        profile=CandidateProfile(
            candidate_id="cand-1",
            full_name="Ada Lovelace",
            email="ada@example.com",
            phone=None,
            location=None,
            created_at="2026-01-01T00:00:00+00:00",
            updated_at="2026-01-01T00:00:00+00:00",
        ),
        experience=(
            ExperienceRecord(
                experience_id="exp-1",
                candidate_id="cand-1",
                employer="Acme",
                title="Platform Engineer",
                start_date="2023-01",
                responsibilities="Deployed containerized workloads on Kubernetes.",
            ),
        ),
        projects=(
            ProjectRecord(
                project_id="proj-1",
                candidate_id="cand-1",
                name="ETL Runner",
                description="Built Apache Airflow batch jobs.",
                technologies=("Apache Airflow", "Docker"),
            ),
        ),
        skills=(
            CandidateSkill(
                skill_id="sk-1",
                candidate_id="cand-1",
                canonical_skill="Redis",
                source=SkillSource.PROFILE,
            ),
        ),
    )
    resume = ResumeDocument(
        resume_id="res-1",
        candidate_id="cand-1",
        safe_storage_ref="c" * 32 + ".pdf",
        original_ext=".pdf",
        file_size_bytes=512,
        page_count=1,
        extracted_text="Built backend services using Python and Postgres.",
        status=ResumeStatus.PROCESSED,
        created_at="2026-01-01T00:00:00+00:00",
    )
    job = JobDescriptionWithRequirements(
        job=JobDescription(
            job_id="job-1",
            title="Backend Engineer",
            company="Tech Co",
            raw_text="JD",
            normalized_text="JD",
            created_at="2026-01-01T00:00:00+00:00",
        ),
        requirements=(
            JobRequirement(
                "r1", "job-1", "PostgreSQL", "PostgreSQL", "Data/Databases", ReviewState.CONFIRMED
            ),
            JobRequirement(
                "r2", "job-1", "Kubernetes", "Kubernetes", "Cloud/DevOps", ReviewState.CONFIRMED
            ),
            JobRequirement(
                "r3",
                "job-1",
                "Apache Airflow",
                "Airflow",
                "Data/Databases",
                ReviewState.CONFIRMED,
            ),
            JobRequirement("r4", "job-1", "Redis", "Redis", "Data/Databases", ReviewState.DETECTED),
            JobRequirement(
                "r5", "job-1", "Terraform", "Terraform", "Cloud/DevOps", ReviewState.CONFIRMED
            ),
        ),
    )

    match_report = MatchingEngine().match(job, profile, resume)
    gap_report = GapAnalyzer().analyze(match_report)
    suggestions = ResumeImprovementEngine().generate(gap_report, profile, resume)

    assert len(suggestions) == 4  # Kubernetes, Airflow, Redis, PostgreSQL alignment

    for suggestion in suggestions:
        assert suggestion.source_evidence_ref.strip() != ""
        assert suggestion.status is SuggestionStatus.PENDING
        # Zero fabricated Terraform suggestion (missing evidence must NEVER be fabricated).
        assert "Terraform" not in suggestion.proposed_wording
        # Zero synthetic percentages or dollar amounts injected.
        assert re.search(r"\d+\s*%|\$\d+", suggestion.proposed_wording) is None

    by_ref = {s.source_evidence_ref: s for s in suggestions}
    assert METRIC_PLACEHOLDER in by_ref["experience:exp-1"].proposed_wording
    assert by_ref["experience:exp-1"].requires_metric_confirmation is True
    assert METRIC_PLACEHOLDER in by_ref["project:proj-1"].proposed_wording
    assert by_ref["project:proj-1"].requires_metric_confirmation is True
    assert "Redis" in by_ref["profile_skill:sk-1"].proposed_wording
    assert "PostgreSQL (Postgres)" in by_ref["resume:res-1"].proposed_wording


@pytest.mark.unit
def test_suggestion_rejects_empty_evidence_ref() -> None:
    with pytest.raises(ValidationError) as exc_info:
        ImprovementSuggestion(
            suggestion_id="s1",
            job_id="j1",
            resume_id="r1",
            target_section="Skills",
            proposed_wording="Add Terraform.",
            rationale="Looks useful.",
            source_evidence_ref="   ",
        )
    assert exc_info.value.error_code == "VALIDATION_ERROR"
