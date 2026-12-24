"""Integration tests for ResumeService ingestion, inspection, and deletion."""

from __future__ import annotations

from pathlib import Path

import pytest

from careerpilot.domain import ResumeStatus
from careerpilot.foundation.exceptions import DocumentProcessingError, NotFoundError
from careerpilot.infrastructure import LocalFileStore
from careerpilot.repositories import (
    SQLiteDatabase,
    SQLiteProfileRepository,
    SQLiteResumeRepository,
)
from careerpilot.services import ProfileService, ResumeService
from tests.fixtures.documents import build_docx, build_text_pdf


def _build_services(tmp_path: Path) -> tuple[SQLiteDatabase, ProfileService, ResumeService, Path]:
    data_dir = tmp_path / "data"
    uploads_dir = data_dir / "uploads"
    db = SQLiteDatabase(data_dir / "careerpilot.db")
    db.initialize()
    profile_repo = SQLiteProfileRepository(db)
    resume_repo = SQLiteResumeRepository(db)
    store = LocalFileStore(uploads_dir)
    profile_service = ProfileService(profile_repo)
    resume_service = ResumeService(
        resume_repository=resume_repo,
        profile_repository=profile_repo,
        file_store=store,
        max_upload_size_mb=5,
        max_upload_pages=20,
    )
    return db, profile_service, resume_service, uploads_dir


@pytest.mark.integration
def test_migration_v2_applied_idempotently(tmp_path: Path) -> None:
    db, _, _, _ = _build_services(tmp_path)
    assert db.applied_migrations() == (1, 2, 3, 4, 5)
    db.initialize()
    assert db.applied_migrations() == (1, 2, 3, 4, 5)


@pytest.mark.integration
def test_upload_inspect_and_manual_delete_pdf_and_docx(tmp_path: Path) -> None:
    _, profile_service, resume_service, uploads_dir = _build_services(tmp_path)
    profile = profile_service.create_profile(full_name="Ada Lovelace", email="ada@example.com")

    pdf_bytes = build_text_pdf(["Ada Lovelace - Senior Python and SQL Engineer"])
    docx_bytes = build_docx(["Ada Lovelace", "Docker, Kubernetes, AWS"])

    pdf_doc = resume_service.upload_resume(
        profile.candidate_id,
        filename="ada_resume.pdf",
        content=pdf_bytes,
    )
    docx_doc = resume_service.upload_resume(
        profile.candidate_id,
        filename="ada_resume.docx",
        content=docx_bytes,
    )

    assert pdf_doc.status is ResumeStatus.PROCESSED
    assert pdf_doc.original_ext == ".pdf"
    assert pdf_doc.file_size_bytes == len(pdf_bytes)
    assert "Senior Python" in resume_service.get_extracted_text(pdf_doc.resume_id)

    # Original uploaded file bytes must remain untouched on disk.
    stored_pdf = uploads_dir / pdf_doc.safe_storage_ref
    stored_docx = uploads_dir / docx_doc.safe_storage_ref
    assert stored_pdf.read_bytes() == pdf_bytes
    assert stored_docx.read_bytes() == docx_bytes

    resumes = resume_service.list_resumes(profile.candidate_id)
    assert len(resumes) == 2

    # Manual delete removes both DB record and physical file from disk.
    resume_service.delete_resume(pdf_doc.resume_id)
    assert not stored_pdf.exists()
    with pytest.raises(NotFoundError):
        resume_service.get_resume(pdf_doc.resume_id)

    resume_service.delete_resume(docx_doc.resume_id)
    assert not stored_docx.exists()
    assert resume_service.list_resumes(profile.candidate_id) == ()


@pytest.mark.integration
def test_rejected_uploads_leave_no_files_on_disk(tmp_path: Path) -> None:
    _, profile_service, resume_service, uploads_dir = _build_services(tmp_path)
    profile = profile_service.create_profile(full_name="Ada Lovelace", email="ada@example.com")

    oversized = b"%PDF-1.4\n" + (b"0" * (5 * 1024 * 1024 + 1))
    with pytest.raises(DocumentProcessingError) as exc_info:
        resume_service.upload_resume(
            profile.candidate_id,
            filename="huge.pdf",
            content=oversized,
        )
    assert exc_info.value.error_code == "FILE_TOO_LARGE"

    with pytest.raises(DocumentProcessingError) as fake_exc:
        resume_service.upload_resume(
            profile.candidate_id,
            filename="malware.pdf",
            content=b"MZ\x90\x00disguised",
        )
    assert fake_exc.value.error_code == "INVALID_FILE_SIGNATURE"

    assert resume_service.list_resumes(profile.candidate_id) == ()
    assert not uploads_dir.exists() or list(uploads_dir.iterdir()) == []


@pytest.mark.integration
def test_upload_requires_existing_candidate(tmp_path: Path) -> None:
    _, _, resume_service, _ = _build_services(tmp_path)
    pdf_bytes = build_text_pdf(["Ada Lovelace Python Engineer"])

    with pytest.raises(NotFoundError):
        resume_service.upload_resume(
            "nonexistent-candidate",
            filename="resume.pdf",
            content=pdf_bytes,
        )
