"""Application service orchestrating secure resume ingestion, extraction, and deletion."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from careerpilot.domain.resume_models import ResumeDocument, ResumeStatus
from careerpilot.foundation.exceptions import DocumentProcessingError, NotFoundError
from careerpilot.foundation.logging import get_logger, operation_context
from careerpilot.infrastructure.docx_extractor import extract_docx_text
from careerpilot.infrastructure.file_store import LocalFileStore, extract_safe_extension
from careerpilot.infrastructure.pdf_extractor import extract_pdf_text
from careerpilot.repositories.profile_repository import SQLiteProfileRepository
from careerpilot.repositories.resume_repository import SQLiteResumeRepository

_logger = get_logger(__name__)
_BYTES_PER_MB = 1024 * 1024


def _new_id() -> str:
    return uuid.uuid4().hex


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


class ResumeService:
    """Handles validated resume upload, immutable local storage, extraction, and deletion."""

    def __init__(
        self,
        *,
        resume_repository: SQLiteResumeRepository,
        profile_repository: SQLiteProfileRepository,
        file_store: LocalFileStore,
        max_upload_size_mb: int = 5,
        max_upload_pages: int = 20,
    ) -> None:
        self._resume_repo = resume_repository
        self._profile_repo = profile_repository
        self._file_store = file_store
        self._max_upload_size_bytes = max_upload_size_mb * _BYTES_PER_MB
        self._max_upload_size_mb = max_upload_size_mb
        self._max_upload_pages = max_upload_pages

    def upload_resume(
        self,
        candidate_id: str,
        *,
        filename: str,
        content: bytes,
    ) -> ResumeDocument:
        """Validate, extract text, store original untouched, and persist metadata."""
        with operation_context():
            if self._profile_repo.get_profile(candidate_id) is None:
                raise NotFoundError(
                    f"Candidate profile {candidate_id} not found.",
                    error_code="PROFILE_NOT_FOUND",
                    user_message="The selected candidate profile was not found.",
                    corrective_action="Create or select a valid candidate profile first.",
                )

            ext = extract_safe_extension(filename)

            if not content:
                raise DocumentProcessingError(
                    "Uploaded resume content is empty.",
                    error_code="EMPTY_FILE",
                    user_message="The uploaded resume file is empty.",
                    corrective_action="Choose a non-empty PDF or DOCX file and try again.",
                )

            file_size_bytes = len(content)
            if file_size_bytes > self._max_upload_size_bytes:
                raise DocumentProcessingError(
                    f"Resume size {file_size_bytes} exceeds limit of "
                    f"{self._max_upload_size_bytes} bytes.",
                    error_code="FILE_TOO_LARGE",
                    user_message=(
                        f"The uploaded file exceeds the {self._max_upload_size_mb} MB size limit."
                    ),
                    corrective_action=(
                        f"Compress or export a smaller resume under {self._max_upload_size_mb} MB."
                    ),
                )

            # Validate structure and extract text BEFORE persisting anything to disk.
            if ext == ".pdf":
                extracted = extract_pdf_text(content, max_pages=self._max_upload_pages)
            else:
                extracted = extract_docx_text(content, max_pages=self._max_upload_pages)

            safe_storage_ref = self._file_store.save_bytes(content, extension=ext)
            document = ResumeDocument(
                resume_id=_new_id(),
                candidate_id=candidate_id,
                safe_storage_ref=safe_storage_ref,
                original_ext=ext,
                file_size_bytes=file_size_bytes,
                page_count=extracted.page_count,
                extracted_text=extracted.extracted_text,
                status=ResumeStatus.PROCESSED,
                created_at=_utc_now_iso(),
            )

            try:
                saved = self._resume_repo.create_resume(document)
            except BaseException:
                # Roll back stored file so DB failures never leave orphan files on disk.
                self._file_store.delete_file(safe_storage_ref)
                raise

            _logger.info(
                "Ingested resume document.",
                extra={
                    "entity": "resume",
                    "candidate_id": candidate_id,
                    "resume_id": saved.resume_id,
                    "ext": saved.original_ext,
                    "size_bytes": saved.file_size_bytes,
                    "page_count": saved.page_count,
                },
            )
            return saved

    def get_resume(self, resume_id: str) -> ResumeDocument:
        """Retrieve a resume document by ID or raise NotFoundError."""
        doc = self._resume_repo.get_resume(resume_id)
        if doc is None:
            raise NotFoundError(
                f"Resume document {resume_id} not found.",
                error_code="RESUME_NOT_FOUND",
                user_message="The requested resume document was not found.",
                corrective_action="Refresh your resumes list or upload a new resume.",
            )
        return doc

    def list_resumes(self, candidate_id: str) -> tuple[ResumeDocument, ...]:
        """List all stored resume documents for a candidate."""
        return self._resume_repo.list_resumes(candidate_id)

    def get_extracted_text(self, resume_id: str) -> str:
        """Return extracted plain text for inspecting a processed resume."""
        return self.get_resume(resume_id).extracted_text

    def delete_resume(self, resume_id: str) -> None:
        """Manually delete both the database record and stored physical file."""
        with operation_context():
            existing = self.get_resume(resume_id)
            deleted = self._resume_repo.delete_resume(resume_id)
            if not deleted:
                raise NotFoundError(
                    f"Resume document {resume_id} not found during delete.",
                    error_code="RESUME_NOT_FOUND",
                    user_message="The requested resume document was not found.",
                )
            file_removed = self._file_store.delete_file(existing.safe_storage_ref)
            _logger.info(
                "Deleted resume document.",
                extra={
                    "entity": "resume",
                    "candidate_id": existing.candidate_id,
                    "resume_id": resume_id,
                    "file_removed": file_removed,
                },
            )
