"""Integration tests for ImprovementService approval workflow and resume immutability."""

from __future__ import annotations

from pathlib import Path

import pytest

from careerpilot.domain import SuggestionStatus
from careerpilot.infrastructure import LocalFileStore
from careerpilot.repositories import (
    SQLiteDatabase,
    SQLiteImprovementRepository,
    SQLiteJobDescriptionRepository,
    SQLiteProfileRepository,
    SQLiteResumeRepository,
)
from careerpilot.services import (
    ImprovementService,
    JobDescriptionService,
    ProfileService,
    ResumeService,
)
from tests.fixtures.documents import build_text_pdf


@pytest.mark.integration
def test_approval_state_machine_and_original_resume_immutability(tmp_path: Path) -> None:
    data_dir = tmp_path / "imp_data"
    db = SQLiteDatabase(data_dir / "careerpilot.db")
    db.initialize()
    assert db.applied_migrations() == (1, 2, 3, 4, 5)

    profile_repo = SQLiteProfileRepository(db)
    resume_repo = SQLiteResumeRepository(db)
    jd_repo = SQLiteJobDescriptionRepository(db)
    imp_repo = SQLiteImprovementRepository(db)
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

    profile = profile_svc.create_profile(full_name="Ada Lovelace", email="ada@example.com")
    profile_svc.add_experience(
        profile.candidate_id,
        employer="Acme",
        title="DevOps Engineer",
        start_date="2023-01",
        responsibilities="Operated Kubernetes clusters.",
    )
    profile_svc.add_skill(profile.candidate_id, canonical_skill="Redis")

    pdf_bytes = build_text_pdf(["Ada Lovelace — Python and Postgres developer."])
    resume = resume_svc.upload_resume(profile.candidate_id, filename="ada.pdf", content=pdf_bytes)
    original_text = resume.extracted_text

    jd = jd_svc.ingest_job_description("Required: Python, PostgreSQL, Kubernetes, Redis, Go.")

    suggestions = imp_svc.generate_suggestions(
        candidate_id=profile.candidate_id,
        resume_id=resume.resume_id,
        job_id=jd.job.job_id,
    )
    assert len(suggestions) == 3  # Kubernetes, Redis, PostgreSQL alignment (NOT Go)
    assert imp_svc.list_approved_suggestions(jd.job.job_id, resume.resume_id) == ()

    s_accept, s_edit, s_reject = suggestions
    imp_svc.accept_suggestion(s_accept.suggestion_id)
    imp_svc.edit_suggestion(
        s_edit.suggestion_id,
        proposed_wording="Edited verified wording confirmed by candidate.",
    )
    imp_svc.reject_suggestion(s_reject.suggestion_id)

    approved = imp_svc.list_approved_suggestions(jd.job.job_id, resume.resume_id)
    assert len(approved) == 2
    approved_statuses = {item.status for item in approved}
    assert approved_statuses == {SuggestionStatus.ACCEPTED, SuggestionStatus.EDITED}
    assert all(item.suggestion_id != s_reject.suggestion_id for item in approved)

    # Re-generating preserves already reviewed suggestions!
    refreshed = imp_svc.generate_suggestions(
        candidate_id=profile.candidate_id,
        resume_id=resume.resume_id,
        job_id=jd.job.job_id,
    )
    assert len(refreshed) == 3
    assert len(imp_svc.list_approved_suggestions(jd.job.job_id, resume.resume_id)) == 2

    # Original resume text and uploaded file must stay completely untouched.
    assert resume_svc.get_extracted_text(resume.resume_id) == original_text
    assert store.read_bytes(resume.safe_storage_ref) == pdf_bytes
