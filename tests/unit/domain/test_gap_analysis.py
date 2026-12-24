"""Unit tests for three-tier skill-gap analysis and fairness guardrails."""

from __future__ import annotations

import pytest

from careerpilot.domain import (
    FORBIDDEN_ABILITY_PHRASES,
    CandidateProfile,
    ExperienceRecord,
    FullCandidateProfile,
    GapAnalyzer,
    GapTier,
    JobDescription,
    JobDescriptionWithRequirements,
    JobRequirement,
    MatchingEngine,
    ResumeDocument,
    ResumeStatus,
    ReviewState,
)


@pytest.mark.unit
def test_three_tier_grouping_citations_and_fairness_phrasing() -> None:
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
                experience_id="exp-9",
                candidate_id="cand-1",
                employer="Acme",
                title="Engineer",
                start_date="2023-01",
                responsibilities="Deployed apps on Kubernetes.",
            ),
        ),
    )
    resume = ResumeDocument(
        resume_id="res-9",
        candidate_id="cand-1",
        safe_storage_ref="b" * 32 + ".pdf",
        original_ext=".pdf",
        file_size_bytes=512,
        page_count=1,
        extracted_text="Built services using Python 3 and Docker.",
        status=ResumeStatus.PROCESSED,
        created_at="2026-01-01T00:00:00+00:00",
    )
    job = JobDescriptionWithRequirements(
        job=JobDescription(
            job_id="job-9",
            title="Cloud Engineer",
            company="Cloud Co",
            raw_text="JD",
            normalized_text="JD",
            created_at="2026-01-01T00:00:00+00:00",
        ),
        requirements=(
            JobRequirement("r1", "job-9", "Python", "Python", "Languages", ReviewState.CONFIRMED),
            JobRequirement(
                "r2", "job-9", "Kubernetes", "K8s", "Cloud/DevOps", ReviewState.DETECTED
            ),
            JobRequirement(
                "r3", "job-9", "Terraform", "Terraform", "Cloud/DevOps", ReviewState.DETECTED
            ),
            JobRequirement(
                "r4", "job-9", "3+ years experience", "3+ years", "Experience", ReviewState.DETECTED
            ),
        ),
    )
    match_report = MatchingEngine().match(job, profile, resume)
    gap_report = GapAnalyzer().analyze(match_report)

    assert len(gap_report.matched) == 1
    assert gap_report.matched[0].criterion == "Python"
    assert gap_report.matched[0].tier is GapTier.MATCHED
    assert "Python 3" in gap_report.matched[0].explanation
    assert "resume:res-9" in gap_report.matched[0].explanation
    assert gap_report.matched[0].needs_candidate_review is False

    assert len(gap_report.partially_matched) == 1
    assert gap_report.partially_matched[0].criterion == "Kubernetes"
    assert gap_report.partially_matched[0].tier is GapTier.PARTIALLY_MATCHED
    assert gap_report.partially_matched[0].basis == "profile_only_absent_from_resume"
    assert "experience:exp-9" in gap_report.partially_matched[0].explanation
    assert gap_report.partially_matched[0].needs_candidate_review is True
    assert gap_report.partially_matched[0].clarification_prompt

    assert len(gap_report.missing_evidence) == 1
    missing = gap_report.missing_evidence[0]
    assert missing.criterion == "Terraform"
    assert missing.tier is GapTier.MISSING_EVIDENCE
    assert "not currently evidenced in provided materials" in missing.explanation.lower()
    assert missing.needs_candidate_review is True
    assert missing.clarification_prompt

    assert gap_report.manual_review_criteria == ("3+ years experience",)
    assert len(gap_report.review_items) == 2

    # Fairness & truthfulness guardrail checks across ALL generated text.
    all_text_blocks = [gap_report.fairness_notice]
    for item in gap_report.all_items:
        assert item.explanation.strip() != ""
        all_text_blocks.append(item.explanation)
        if item.clarification_prompt:
            all_text_blocks.append(item.clarification_prompt)

    combined_lower = "\n".join(all_text_blocks).lower()
    for forbidden in FORBIDDEN_ABILITY_PHRASES:
        assert forbidden not in combined_lower, f"Forbidden phrasing found: {forbidden!r}"

    # Determinism check.
    assert GapAnalyzer().analyze(match_report) == gap_report
