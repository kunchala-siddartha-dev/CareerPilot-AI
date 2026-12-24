"""Integration tests for MatchService across persisted profile, resume, and JD data."""

from __future__ import annotations

from pathlib import Path

import pytest

from careerpilot.domain import CoverageStatus, SkillSource
from careerpilot.foundation.exceptions import NotFoundError, ValidationError
from careerpilot.infrastructure import LocalFileStore
from careerpilot.repositories import (
    SQLiteDatabase,
    SQLiteJobDescriptionRepository,
    SQLiteProfileRepository,
    SQLiteResumeRepository,
)
from careerpilot.services import (
    JobDescriptionService,
    MatchService,
    ProfileService,
    ResumeService,
)
from tests.fixtures.documents import build_text_pdf


def _build_stack(
    tmp_path: Path,
) -> tuple[ProfileService, ResumeService, JobDescriptionService, MatchService]:
    data_dir = tmp_path / "match_data"
    db = SQLiteDatabase(data_dir / "careerpilot.db")
    db.initialize()
    profile_repo = SQLiteProfileRepository(db)
    resume_repo = SQLiteResumeRepository(db)
    jd_repo = SQLiteJobDescriptionRepository(db)
    store = LocalFileStore(data_dir / "uploads")
    return (
        ProfileService(profile_repo),
        ResumeService(
            resume_repository=resume_repo,
            profile_repository=profile_repo,
            file_store=store,
        ),
        JobDescriptionService(jd_repo),
        MatchService(
            profile_repository=profile_repo,
            resume_repository=resume_repo,
            jd_repository=jd_repo,
        ),
    )


@pytest.mark.integration
def test_end_to_end_match_service_and_ownership_guard(tmp_path: Path) -> None:
    profile_svc, resume_svc, jd_svc, match_svc = _build_stack(tmp_path)

    p1 = profile_svc.create_profile(full_name="Ada Lovelace", email="ada@example.com")
    profile_svc.add_skill(p1.candidate_id, canonical_skill="Kubernetes", source=SkillSource.PROFILE)

    p2 = profile_svc.create_profile(full_name="Grace Hopper", email="grace@example.com")

    pdf_bytes = build_text_pdf(["Ada Lovelace — Python, Docker, SQL"])
    resume = resume_svc.upload_resume(p1.candidate_id, filename="ada.pdf", content=pdf_bytes)

    jd = jd_svc.ingest_job_description(
        "Required: Python, Docker, Kubernetes, Terraform. Bachelor's degree."
    )

    report = match_svc.match_candidate_to_job(
        candidate_id=p1.candidate_id,
        resume_id=resume.resume_id,
        job_id=jd.job.job_id,
    )
    assert report.coverage_status is CoverageStatus.CALCULATED
    assert report.total_usable_required_skills == 4
    assert report.matched_count == 2  # Python, Docker
    assert report.partial_count == 1  # Kubernetes (profile only)
    assert report.missing_count == 1  # Terraform
    assert report.skill_coverage_pct == 50.0

    # Cross-candidate resume mismatch must fail with ValidationError.
    with pytest.raises(ValidationError) as exc_info:
        match_svc.match_candidate_to_job(
            candidate_id=p2.candidate_id,
            resume_id=resume.resume_id,
            job_id=jd.job.job_id,
        )
    assert exc_info.value.error_code == "RESUME_CANDIDATE_MISMATCH"

    with pytest.raises(NotFoundError):
        match_svc.match_candidate_to_job(
            candidate_id=p1.candidate_id,
            resume_id=resume.resume_id,
            job_id="missing-job-id",
        )
