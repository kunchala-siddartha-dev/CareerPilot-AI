"""Unit tests for deterministic resume-to-job matching engine."""

from __future__ import annotations

import pytest

from careerpilot.domain import (
    CandidateProfile,
    CandidateSkill,
    CoverageStatus,
    ExperienceRecord,
    FullCandidateProfile,
    JobDescription,
    JobDescriptionWithRequirements,
    JobRequirement,
    MatchingEngine,
    MatchStatus,
    ProjectRecord,
    ResumeDocument,
    ResumeStatus,
    ReviewState,
    SkillSource,
)


def _sample_profile() -> FullCandidateProfile:
    return FullCandidateProfile(
        profile=CandidateProfile(
            candidate_id="cand-1",
            full_name="Ada Lovelace",
            email="ada@example.com",
            phone=None,
            location="London",
            created_at="2026-01-01T00:00:00+00:00",
            updated_at="2026-01-01T00:00:00+00:00",
        ),
        experience=(
            ExperienceRecord(
                experience_id="exp-1",
                candidate_id="cand-1",
                employer="Acme",
                title="Data Engineer",
                start_date="2023-01",
                responsibilities="Maintained Kubernetes (K8s) clusters.",
            ),
        ),
        projects=(
            ProjectRecord(
                project_id="proj-1",
                candidate_id="cand-1",
                name="API Platform",
                description="Built backend services.",
                technologies=("PostgreSQL", "Docker"),
            ),
        ),
        skills=(
            CandidateSkill(
                skill_id="sk-1",
                candidate_id="cand-1",
                canonical_skill="Python",
                source=SkillSource.PROFILE,
            ),
        ),
    )


def _sample_resume(text: str) -> ResumeDocument:
    return ResumeDocument(
        resume_id="res-1",
        candidate_id="cand-1",
        safe_storage_ref="a" * 32 + ".pdf",
        original_ext=".pdf",
        file_size_bytes=1234,
        page_count=1,
        extracted_text=text,
        status=ResumeStatus.PROCESSED,
        created_at="2026-01-01T00:00:00+00:00",
    )


def _sample_job(requirements: tuple[JobRequirement, ...]) -> JobDescriptionWithRequirements:
    return JobDescriptionWithRequirements(
        job=JobDescription(
            job_id="job-1",
            title="Backend Engineer",
            company="Tech Co",
            raw_text="Sample JD",
            normalized_text="Sample JD",
            created_at="2026-01-01T00:00:00+00:00",
        ),
        requirements=requirements,
    )


@pytest.mark.unit
def test_exact_coverage_arithmetic_and_determinism() -> None:
    # 5 usable required skills: Python, SQL, Docker (in resume => matched = 3),
    # Kubernetes (in profile experience only => partial = 1), Terraform (nowhere => missing = 1).
    # Plus 1 removed skill (Java) and 1 non-skill criterion (Bachelor's Degree).
    reqs = (
        JobRequirement("r1", "job-1", "Python", "Python", "Languages", ReviewState.CONFIRMED),
        JobRequirement("r2", "job-1", "SQL", "SQL", "Data/Databases", ReviewState.CONFIRMED),
        JobRequirement("r3", "job-1", "Docker", "Docker", "Cloud/DevOps", ReviewState.CONFIRMED),
        JobRequirement("r4", "job-1", "Kubernetes", "K8s", "Cloud/DevOps", ReviewState.DETECTED),
        JobRequirement(
            "r5", "job-1", "Terraform", "Terraform", "Cloud/DevOps", ReviewState.DETECTED
        ),
        JobRequirement("r6", "job-1", "Java", "Java", "Languages", ReviewState.REMOVED),
        JobRequirement(
            "r7", "job-1", "Bachelor's Degree", "Bachelor's", "Education", ReviewState.CONFIRMED
        ),
    )
    engine = MatchingEngine()
    profile = _sample_profile()
    resume = _sample_resume("Experienced with Python 3, SQL queries, and Docker containers.")
    job = _sample_job(reqs)

    first = engine.match(job, profile, resume)
    second = engine.match(job, profile, resume)

    assert first == second
    assert first.vocab_version == "1.0.0"
    assert first.coverage_status is CoverageStatus.CALCULATED
    assert first.total_usable_required_skills == 5
    assert first.matched_count == 3
    assert first.partial_count == 1
    assert first.missing_count == 1
    assert first.skill_coverage_pct == 60.0
    assert len(first.non_skill_requirements) == 1
    assert first.non_skill_requirements[0].canonical_skill_or_criterion == "Bachelor's Degree"

    # Non-ATS wording check.
    assert "ats" not in first.methodology_note.lower()
    assert "hiring probability" not in first.methodology_note.lower()

    by_name = {item.canonical_skill_or_criterion: item for item in first.results}
    assert "Java" not in by_name

    assert by_name["Python"].status is MatchStatus.MATCHED
    assert "resume:res-1" in by_name["Python"].evidence_refs
    assert "profile_skill:sk-1" in by_name["Python"].evidence_refs
    assert by_name["Python"].vocab_version == "1.0.0"

    assert by_name["Kubernetes"].status is MatchStatus.PARTIAL
    assert by_name["Kubernetes"].evidence_refs == ("experience:exp-1",)
    assert by_name["Kubernetes"].evidence_ref == "experience:exp-1"

    assert by_name["Terraform"].status is MatchStatus.MISSING
    assert by_name["Terraform"].evidence_ref is None
    assert by_name["Terraform"].evidence_refs == ()


@pytest.mark.unit
def test_zero_usable_required_skills_returns_not_calculable() -> None:
    reqs = (
        JobRequirement(
            "r1", "job-1", "Bachelor's Degree", "Bachelor's", "Education", ReviewState.CONFIRMED
        ),
        JobRequirement("r2", "job-1", "Python", "Python", "Languages", ReviewState.REMOVED),
    )
    engine = MatchingEngine()
    report = engine.match(_sample_job(reqs), _sample_profile(), _sample_resume("Python Docker"))

    assert report.coverage_status is CoverageStatus.NOT_CALCULABLE
    assert report.skill_coverage_pct is None
    assert report.total_usable_required_skills == 0
    assert report.matched_count == 0
    assert report.results == ()
    assert len(report.non_skill_requirements) == 1
