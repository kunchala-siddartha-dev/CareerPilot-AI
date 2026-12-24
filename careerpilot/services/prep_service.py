"""Application service for assembling approved packages, DOCX export, and manual checklist."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from pathlib import Path

from careerpilot.domain.application_prep import (
    OFFICIAL_SUBMISSION_CHECKLIST,
    ApplicationDraft,
    ApplicationPackage,
    ChecklistItem,
    SubmissionStatus,
)
from careerpilot.foundation.exceptions import NotFoundError, ValidationError
from careerpilot.foundation.logging import get_logger, operation_context
from careerpilot.infrastructure.docx_exporter import (
    delete_export_file,
    export_application_docx,
    read_export_bytes,
)
from careerpilot.repositories.draft_repository import SQLiteDraftRepository
from careerpilot.repositories.improvement_repository import SQLiteImprovementRepository
from careerpilot.repositories.jd_repository import SQLiteJobDescriptionRepository
from careerpilot.repositories.profile_repository import SQLiteProfileRepository
from careerpilot.repositories.resume_repository import SQLiteResumeRepository

_logger = get_logger(__name__)


def _new_id() -> str:
    return uuid.uuid4().hex


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


class ApplicationPrepService:
    """Builds approved-only DOCX drafts and manages candidate-led submission confirmation."""

    def __init__(
        self,
        *,
        draft_repository: SQLiteDraftRepository,
        profile_repository: SQLiteProfileRepository,
        resume_repository: SQLiteResumeRepository,
        jd_repository: SQLiteJobDescriptionRepository,
        improvement_repository: SQLiteImprovementRepository,
        exports_dir: Path,
    ) -> None:
        self._draft_repo = draft_repository
        self._profile_repo = profile_repository
        self._resume_repo = resume_repository
        self._jd_repo = jd_repository
        self._improvement_repo = improvement_repository
        self._exports_dir = exports_dir.resolve()

    @staticmethod
    def get_submission_checklist() -> tuple[ChecklistItem, ...]:
        """Return the standard candidate-led official submission checklist."""
        return OFFICIAL_SUBMISSION_CHECKLIST

    def export_draft(
        self,
        *,
        candidate_id: str,
        resume_id: str,
        job_id: str,
    ) -> tuple[ApplicationDraft, ApplicationPackage]:
        """Assemble strictly approved content and export a clean .docx resume draft."""
        with operation_context():
            full_profile = self._profile_repo.get_full_profile(candidate_id)
            if full_profile is None:
                raise NotFoundError(
                    f"Candidate profile {candidate_id} not found.",
                    error_code="PROFILE_NOT_FOUND",
                    user_message="The selected candidate profile was not found.",
                )

            resume = self._resume_repo.get_resume(resume_id)
            if resume is None:
                raise NotFoundError(
                    f"Resume document {resume_id} not found.",
                    error_code="RESUME_NOT_FOUND",
                    user_message="The selected resume document was not found.",
                )
            if resume.candidate_id != candidate_id:
                raise ValidationError(
                    "Resume document does not belong to the selected candidate.",
                    error_code="RESUME_CANDIDATE_MISMATCH",
                    user_message="Select a resume belonging to the active candidate profile.",
                )

            job_data = self._jd_repo.get_job_with_requirements(job_id)
            if job_data is None:
                raise NotFoundError(
                    f"Job description {job_id} not found.",
                    error_code="JOB_NOT_FOUND",
                    user_message="The selected job description was not found.",
                )

            approved = self._improvement_repo.list_approved_suggestions(job_id, resume_id)
            package = ApplicationPackage(
                candidate_profile=full_profile,
                job=job_data.job,
                approved_suggestions=approved,
                base_resume_text=resume.extracted_text,
            )

            safe_export_ref, _ = export_application_docx(package, self._exports_dir)
            draft = ApplicationDraft(
                draft_id=_new_id(),
                candidate_id=candidate_id,
                job_id=job_id,
                resume_id=resume_id,
                safe_export_ref=safe_export_ref,
                approved_suggestion_ids=tuple(s.suggestion_id for s in approved),
                submission_status=SubmissionStatus.DRAFT,
                submitted_at=None,
                created_at=_utc_now_iso(),
            )
            try:
                saved = self._draft_repo.create_draft(draft)
            except BaseException:
                delete_export_file(safe_export_ref, self._exports_dir)
                raise

            _logger.info(
                "Exported approved application DOCX draft.",
                extra={
                    "entity": "application_draft",
                    "draft_id": saved.draft_id,
                    "candidate_id": candidate_id,
                    "job_id": job_id,
                    "resume_id": resume_id,
                    "approved_count": len(approved),
                },
            )
            return saved, package

    def get_draft(self, draft_id: str) -> ApplicationDraft:
        """Fetch an exported draft by ID."""
        draft = self._draft_repo.get_draft(draft_id)
        if draft is None:
            raise NotFoundError(
                f"Application draft {draft_id} not found.",
                error_code="DRAFT_NOT_FOUND",
                user_message="The requested exported draft was not found.",
            )
        return draft

    def list_drafts(self, candidate_id: str) -> tuple[ApplicationDraft, ...]:
        """List all exported drafts belonging to a candidate."""
        return self._draft_repo.list_drafts(candidate_id)

    def get_draft_bytes(self, draft_id: str) -> bytes:
        """Read raw bytes of an exported .docx draft for download."""
        draft = self.get_draft(draft_id)
        return read_export_bytes(draft.safe_export_ref, self._exports_dir)

    def confirm_manual_submission(self, draft_id: str) -> ApplicationDraft:
        """Record submission strictly after the candidate submits on the official portal."""
        with operation_context():
            self.get_draft(draft_id)
            submitted_at = _utc_now_iso()
            self._draft_repo.mark_submitted_manually(draft_id, submitted_at=submitted_at)
            updated = self.get_draft(draft_id)
            _logger.info(
                "Recorded manual submission confirmation.",
                extra={
                    "entity": "application_draft",
                    "draft_id": draft_id,
                    "submission_status": updated.submission_status.value,
                },
            )
            return updated

    def delete_draft(self, draft_id: str) -> None:
        """Manually delete both the draft DB record and physical .docx file from disk."""
        with operation_context():
            existing = self.get_draft(draft_id)
            self._draft_repo.delete_draft(draft_id)
            removed = delete_export_file(existing.safe_export_ref, self._exports_dir)
            _logger.info(
                "Deleted application draft.",
                extra={
                    "entity": "application_draft",
                    "draft_id": draft_id,
                    "file_removed": removed,
                },
            )
