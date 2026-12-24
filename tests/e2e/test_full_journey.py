"""End-to-end journey test across all MVP segments (0 through 9 composition root)."""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from docx import Document

from careerpilot.domain import (
    FORBIDDEN_ABILITY_PHRASES,
    METRIC_PLACEHOLDER,
    CoverageStatus,
    GapTier,
    SkillSource,
    SubmissionStatus,
    SuggestionStatus,
)
from careerpilot.foundation import load_settings
from careerpilot.ui.components import build_disclosure_message
from careerpilot.ui.context import build_app_context
from tests.fixtures.documents import build_text_pdf


@pytest.mark.integration
def test_complete_mvp_user_journey_and_manual_cleanup(tmp_path: Path) -> None:
    settings = load_settings(
        use_env_file=False,
        app_env="test",
        data_dir=tmp_path / "careerpilot_e2e_data",
    )
    ctx = build_app_context(settings)
    assert ctx.vocab_version == "1.0.0"

    # Disclosure banner check.
    disclosure = build_disclosure_message(ctx.vocab_version)
    assert "deterministic" in disclosure.lower()
    assert f"v{ctx.vocab_version}" in disclosure
    assert "not" in disclosure.lower() and "ats" in disclosure.lower()

    # 1. Create structured candidate profile with verified evidence.
    profile = ctx.profile_service.create_profile(
        full_name="Ada Lovelace",
        email="ada.lovelace@example.com",
        phone="+44 20 7946 0958",
        location="London, UK",
    )
    ctx.profile_service.add_education(
        profile.candidate_id,
        institution="University of London",
        qualification="B.Sc.",
        field="Mathematics & Computing",
        start_date="2019-09",
        end_date="2022-06",
    )
    ctx.profile_service.add_experience(
        profile.candidate_id,
        employer="Analytical Systems",
        title="Software Engineer",
        start_date="2022-07",
        responsibilities="Operated Kubernetes clusters and CI/CD pipelines.",
    )
    ctx.profile_service.add_project(
        profile.candidate_id,
        name="Pipeline Monitor",
        description="Built Python monitoring utility.",
        technologies=("Python", "Redis"),
    )
    ctx.profile_service.add_skill(
        profile.candidate_id,
        canonical_skill="Redis",
        proficiency="Intermediate",
        source=SkillSource.PROFILE,
    )

    # 2. Upload text-based PDF resume (untouched original stored).
    resume_bytes = build_text_pdf(
        [
            "Ada Lovelace",
            "Backend engineer skilled in Python 3, Postgres, and Docker.",
        ]
    )
    resume = ctx.resume_service.upload_resume(
        profile.candidate_id,
        filename="ada_resume.pdf",
        content=resume_bytes,
    )
    original_text = ctx.resume_service.get_extracted_text(resume.resume_id)
    assert "Python 3" in original_text

    # 3. Paste JD, extract requirements, confirm/remove.
    jd_data = ctx.jd_service.ingest_job_description(
        "Required: Python, PostgreSQL, Docker, Kubernetes, Redis, Terraform.\n"
        "Plus 3+ years of experience and a Bachelor's degree. Java optional.",
        title="Cloud Backend Engineer",
        company="Example Cloud Inc",
    )
    by_name = {r.canonical_skill_or_criterion: r for r in jd_data.requirements}
    ctx.jd_service.confirm_requirement(jd_data.job.job_id, by_name["Python"].requirement_id)
    ctx.jd_service.remove_requirement(jd_data.job.job_id, by_name["Java"].requirement_id)

    # 4. Deterministic matching & 3-tier gap analysis.
    match_report = ctx.match_service.match_candidate_to_job(
        candidate_id=profile.candidate_id,
        resume_id=resume.resume_id,
        job_id=jd_data.job.job_id,
    )
    assert match_report.coverage_status is CoverageStatus.CALCULATED
    assert match_report.total_usable_required_skills == 6
    assert match_report.matched_count == 3  # Python, PostgreSQL, Docker
    assert match_report.partial_count == 2  # Kubernetes, Redis
    assert match_report.missing_count == 1  # Terraform
    assert match_report.skill_coverage_pct == 50.0

    gap_report = ctx.gap_analyzer.analyze(match_report)
    assert {i.criterion for i in gap_report.missing_evidence} == {"Terraform"}
    assert all(i.tier is GapTier.MISSING_EVIDENCE for i in gap_report.missing_evidence)
    for item in gap_report.all_items:
        lower = item.explanation.lower()
        for forbidden in FORBIDDEN_ABILITY_PHRASES:
            assert forbidden not in lower

    # 5. Generate evidence-linked suggestions & run Accept / Edit / Reject / Pending workflow.
    suggestions = ctx.improvement_service.generate_suggestions(
        candidate_id=profile.candidate_id,
        resume_id=resume.resume_id,
        job_id=jd_data.job.job_id,
    )
    assert len(suggestions) == 4  # Kubernetes, Redis, Python 3->Python, Postgres->PostgreSQL
    assert all(s.source_evidence_ref for s in suggestions)
    assert all("Terraform" not in s.proposed_wording for s in suggestions)

    exp_suggestions = [s for s in suggestions if s.target_section == "Experience"]
    assert len(exp_suggestions) == 1
    assert METRIC_PLACEHOLDER in exp_suggestions[0].proposed_wording

    s_accept, s_edit, s_reject, s_pending = suggestions
    ctx.improvement_service.accept_suggestion(s_accept.suggestion_id)
    edited_bullet = "Approved edited resume line verified by candidate."
    ctx.improvement_service.edit_suggestion(s_edit.suggestion_id, proposed_wording=edited_bullet)
    ctx.improvement_service.reject_suggestion(s_reject.suggestion_id)
    # Leave s_pending in 'pending' state to confirm both pending & rejected are excluded.

    approved = ctx.improvement_service.list_approved_suggestions(
        jd_data.job.job_id,
        resume.resume_id,
    )
    assert len(approved) == 2
    assert {s.status for s in approved} == {SuggestionStatus.ACCEPTED, SuggestionStatus.EDITED}
    assert s_pending.suggestion_id not in {s.suggestion_id for s in approved}

    # 6. Export approved-only DOCX draft & verify contents.
    draft, package = ctx.prep_service.export_draft(
        candidate_id=profile.candidate_id,
        resume_id=resume.resume_id,
        job_id=jd_data.job.job_id,
    )
    assert len(package.checklist) >= 4
    exported_bytes = ctx.prep_service.get_draft_bytes(draft.draft_id)
    parsed = Document(io.BytesIO(exported_bytes))
    docx_text = "\n".join(p.text for p in parsed.paragraphs)
    assert "Ada Lovelace" in docx_text
    assert edited_bullet in docx_text
    assert s_reject.proposed_wording not in docx_text
    assert s_pending.proposed_wording not in docx_text

    # 7. Confirm manual submission.
    submitted = ctx.prep_service.confirm_manual_submission(draft.draft_id)
    assert submitted.submission_status is SubmissionStatus.SUBMITTED_MANUALLY
    assert submitted.submitted_at is not None

    # Original resume stayed immutable throughout.
    assert ctx.resume_service.get_extracted_text(resume.resume_id) == original_text

    # 8. Manual cleanup removes all DB records and physical files.
    export_file = settings.data_dir / "exports" / draft.safe_export_ref
    upload_file = settings.data_dir / "uploads" / resume.safe_storage_ref
    assert export_file.exists()
    assert upload_file.exists()

    ctx.prep_service.delete_draft(draft.draft_id)
    ctx.resume_service.delete_resume(resume.resume_id)
    ctx.jd_service.delete_job_description(jd_data.job.job_id)
    ctx.profile_service.wipe_all_profiles()

    assert not export_file.exists()
    assert not upload_file.exists()
    assert ctx.profile_service.list_profiles() == ()
    assert ctx.jd_service.list_job_descriptions() == ()
