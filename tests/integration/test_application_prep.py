"""Integration tests for ApplicationPrepService, DOCX export, and manual submission."""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from docx import Document

from careerpilot.domain import (
    ApplicationPackage,
    ImprovementSuggestion,
    SubmissionStatus,
    SuggestionStatus,
)
from careerpilot.foundation.exceptions import (
    DocumentProcessingError,
    NotFoundError,
    ValidationError,
)
from careerpilot.infrastructure import LocalFileStore, resolve_export_path
from careerpilot.repositories import (
    SQLiteDatabase,
    SQLiteDraftRepository,
    SQLiteImprovementRepository,
    SQLiteJobDescriptionRepository,
    SQLiteProfileRepository,
    SQLiteResumeRepository,
)
from careerpilot.services import (
    ApplicationPrepService,
    ImprovementService,
    JobDescriptionService,
    ProfileService,
    ResumeService,
)
from tests.fixtures.documents import build_text_pdf


@pytest.mark.integration
def test_docx_export_includes_only_approved_suggestions_and_supports_delete(
    tmp_path: Path,
) -> None:
    data_dir = tmp_path / "prep_data"
    exports_dir = data_dir / "exports"
    db = SQLiteDatabase(data_dir / "careerpilot.db")
    db.initialize()
    assert db.applied_migrations() == (1, 2, 3, 4, 5)

    profile_repo = SQLiteProfileRepository(db)
    resume_repo = SQLiteResumeRepository(db)
    jd_repo = SQLiteJobDescriptionRepository(db)
    imp_repo = SQLiteImprovementRepository(db)
    draft_repo = SQLiteDraftRepository(db)
    store = LocalFileStore(data_dir / "uploads")

    profile_svc = ProfileService(profile_repo)
    resume_svc = ResumeService(
        resume_repository=resume_repo,
        profile_repository=profile_repo,
        file_store=store,
    )
    jd_svc = JobDescriptionService(jd_repo)
    imp_svc = ImprovementService(
        improvement_repository=imp_repo,
        profile_repository=profile_repo,
        resume_repository=resume_repo,
        jd_repository=jd_repo,
    )
    prep_svc = ApplicationPrepService(
        draft_repository=draft_repo,
        profile_repository=profile_repo,
        resume_repository=resume_repo,
        jd_repository=jd_repo,
        improvement_repository=imp_repo,
        exports_dir=exports_dir,
    )

    profile = profile_svc.create_profile(
        full_name="Ada Lovelace",
        email="ada@example.com",
        location="London, UK",
    )
    profile_svc.add_education(
        profile.candidate_id,
        institution="University of London",
        qualification="B.Sc.",
        field="Mathematics",
        start_date="2020-09",
        end_date="2023-06",
    )
    profile_svc.add_experience(
        profile.candidate_id,
        employer="Analytical Corp",
        title="Software Engineer",
        start_date="2023-07",
        responsibilities="Operated Kubernetes clusters.",
    )
    profile_svc.add_project(
        profile.candidate_id,
        name="Data Runner",
        description="Deterministic batch pipeline.",
        technologies=["Python", "Redis"],
    )
    profile_svc.add_skill(profile.candidate_id, canonical_skill="Redis")

    pdf_bytes = build_text_pdf(["Ada Lovelace — Python and Postgres developer."])
    resume = resume_svc.upload_resume(profile.candidate_id, filename="ada.pdf", content=pdf_bytes)
    jd = jd_svc.ingest_job_description(
        "Required: Python, PostgreSQL, Kubernetes, Redis.",
        title="Platform Engineer",
        company="Cloud Labs",
    )

    suggestions = imp_svc.generate_suggestions(
        candidate_id=profile.candidate_id,
        resume_id=resume.resume_id,
        job_id=jd.job.job_id,
    )
    assert len(suggestions) == 3

    s_accept, s_edit, s_reject = suggestions
    imp_svc.accept_suggestion(s_accept.suggestion_id)
    edited_text = "APPROVED_CUSTOM_EDITED_BULLET_77"
    imp_svc.edit_suggestion(s_edit.suggestion_id, proposed_wording=edited_text)
    imp_svc.reject_suggestion(s_reject.suggestion_id)

    draft, package = prep_svc.export_draft(
        candidate_id=profile.candidate_id,
        resume_id=resume.resume_id,
        job_id=jd.job.job_id,
    )
    assert draft.submission_status is SubmissionStatus.DRAFT
    assert draft.submitted_at is None
    assert len(draft.approved_suggestion_ids) == 2
    assert s_reject.suggestion_id not in draft.approved_suggestion_ids
    assert len(package.checklist) >= 4

    # Open exported .docx via python-docx and inspect content.
    docx_bytes = prep_svc.get_draft_bytes(draft.draft_id)
    parsed_doc = Document(io.BytesIO(docx_bytes))
    full_text = "\n".join(para.text for para in parsed_doc.paragraphs)

    assert "Ada Lovelace" in full_text
    assert "Platform Engineer" in full_text
    assert "Approved Role-Tailored Updates" in full_text
    assert edited_text in full_text
    assert s_reject.proposed_wording not in full_text

    # Manual submission confirmation updates status & timestamp.
    confirmed = prep_svc.confirm_manual_submission(draft.draft_id)
    assert confirmed.submission_status is SubmissionStatus.SUBMITTED_MANUALLY
    assert confirmed.submitted_at is not None

    # Manual delete removes DB row AND physical .docx file.
    export_path = exports_dir / draft.safe_export_ref
    assert export_path.exists()
    prep_svc.delete_draft(draft.draft_id)
    assert not export_path.exists()
    with pytest.raises(NotFoundError):
        prep_svc.get_draft(draft.draft_id)


@pytest.mark.unit
def test_package_rejects_unapproved_suggestions_and_traversal_export_refs(tmp_path: Path) -> None:
    with pytest.raises(DocumentProcessingError):
        resolve_export_path("../escape.docx", tmp_path)
    with pytest.raises(DocumentProcessingError):
        resolve_export_path("not-a-uuid.docx", tmp_path)

    # Direct domain guard rejects pending/rejected suggestions.
    from careerpilot.domain import (
        CandidateProfile,
        FullCandidateProfile,
        JobDescription,
    )

    pending = ImprovementSuggestion(
        suggestion_id="s-pend",
        job_id="j1",
        resume_id="r1",
        target_section="Skills",
        proposed_wording="Should be blocked.",
        rationale="Pending review.",
        source_evidence_ref="profile_skill:sk1",
        status=SuggestionStatus.PENDING,
    )
    with pytest.raises(ValidationError) as exc_info:
        ApplicationPackage(
            candidate_profile=FullCandidateProfile(
                profile=CandidateProfile(
                    candidate_id="c1",
                    full_name="Ada",
                    email="ada@example.com",
                    phone=None,
                    location=None,
                    created_at="2026-01-01T00:00:00+00:00",
                    updated_at="2026-01-01T00:00:00+00:00",
                )
            ),
            job=JobDescription(
                job_id="j1",
                title="SWE",
                company="Co",
                raw_text="JD",
                normalized_text="JD",
                created_at="2026-01-01T00:00:00+00:00",
            ),
            approved_suggestions=(pending,),
            base_resume_text="Base resume",
        )
    assert exc_info.value.error_code == "UNAPPROVED_SUGGESTION"
