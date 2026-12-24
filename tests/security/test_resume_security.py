"""Security tests for resume path traversal defense and PII-free logging."""

from __future__ import annotations

import io
import json
import logging
from pathlib import Path

import pytest

from careerpilot.foundation.logging import JsonLogFormatter, PIIRedactionFilter
from careerpilot.infrastructure import LocalFileStore
from careerpilot.repositories import (
    SQLiteDatabase,
    SQLiteProfileRepository,
    SQLiteResumeRepository,
)
from careerpilot.services import ProfileService, ResumeService
from tests.fixtures.documents import build_text_pdf


def _build_services(tmp_path: Path) -> tuple[ProfileService, ResumeService, Path]:
    data_dir = tmp_path / "sec_data"
    uploads_dir = data_dir / "uploads"
    db = SQLiteDatabase(data_dir / "careerpilot.db")
    db.initialize()
    profile_repo = SQLiteProfileRepository(db)
    resume_repo = SQLiteResumeRepository(db)
    store = LocalFileStore(uploads_dir)
    return (
        ProfileService(profile_repo),
        ResumeService(
            resume_repository=resume_repo,
            profile_repository=profile_repo,
            file_store=store,
        ),
        uploads_dir,
    )


@pytest.mark.security
def test_path_traversal_filename_is_neutralized_to_uuid(tmp_path: Path) -> None:
    profile_service, resume_service, uploads_dir = _build_services(tmp_path)
    profile = profile_service.create_profile(full_name="Test Candidate", email="tc@example.com")

    pdf_bytes = build_text_pdf(["Test Candidate resume text for traversal defense."])
    doc = resume_service.upload_resume(
        profile.candidate_id,
        filename="../../evil.pdf",
        content=pdf_bytes,
    )

    assert ".." not in doc.safe_storage_ref
    assert "/" not in doc.safe_storage_ref
    assert "\\" not in doc.safe_storage_ref
    assert doc.safe_storage_ref.endswith(".pdf")

    stored_path = (uploads_dir / doc.safe_storage_ref).resolve()
    assert stored_path.is_relative_to(uploads_dir.resolve())
    assert stored_path.exists()
    assert not (tmp_path / "evil.pdf").exists()

    resume_service.delete_resume(doc.resume_id)
    assert not stored_path.exists()


@pytest.mark.security
def test_resume_service_logs_exclude_original_filename_and_extracted_text(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    profile_service, resume_service, _ = _build_services(tmp_path)
    profile = profile_service.create_profile(full_name="Secret Name", email="secret@example.com")

    sentinel_filename = "Confidential_John_Doe_CV_2026.pdf"
    sentinel_text = "ULTRA_PRIVATE_RESUME_CONTENT_TOKEN_42"
    pdf_bytes = build_text_pdf([sentinel_text])

    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.addFilter(PIIRedactionFilter())
    handler.setFormatter(JsonLogFormatter())

    service_logger = logging.getLogger("careerpilot.services.resume_service")
    previous_level = service_logger.level
    service_logger.setLevel(logging.INFO)
    service_logger.addHandler(handler)
    try:
        with caplog.at_level(logging.INFO, logger="careerpilot.services.resume_service"):
            doc = resume_service.upload_resume(
                profile.candidate_id,
                filename=sentinel_filename,
                content=pdf_bytes,
            )
            resume_service.delete_resume(doc.resume_id)
    finally:
        service_logger.removeHandler(handler)
        service_logger.setLevel(previous_level)

    assert len(caplog.records) >= 2
    raw_text = "\n".join(
        json.dumps(
            {"msg": record.getMessage(), "args": str(record.args), "keys": repr(record.__dict__)}
        )
        for record in caplog.records
    )
    formatted = stream.getvalue()

    for sentinel in (sentinel_filename, sentinel_text):
        assert sentinel not in raw_text, f"Raw log leaked sensitive value: {sentinel!r}"
        assert sentinel not in formatted, f"Formatted log leaked sensitive value: {sentinel!r}"

    lines = formatted.splitlines()
    assert len(lines) >= 2
    for line in lines:
        assert json.loads(line)["operation_id"] != "none"
