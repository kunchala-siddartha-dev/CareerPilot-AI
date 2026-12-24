"""Application service for untrusted JD ingestion, extraction, and review workflows."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from careerpilot.domain.jd_extractor import JDRequirementExtractor
from careerpilot.domain.jd_models import (
    JobDescription,
    JobDescriptionWithRequirements,
    JobRequirement,
    ReviewState,
    normalize_jd_text,
)
from careerpilot.foundation.exceptions import NotFoundError
from careerpilot.foundation.logging import get_logger, operation_context
from careerpilot.repositories.jd_repository import SQLiteJobDescriptionRepository

_logger = get_logger(__name__)


def _new_id() -> str:
    return uuid.uuid4().hex


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


class JobDescriptionService:
    """Coordinates JD normalization, deterministic requirement extraction, and user review."""

    def __init__(
        self,
        repository: SQLiteJobDescriptionRepository,
        extractor: JDRequirementExtractor | None = None,
    ) -> None:
        self._repo = repository
        self._extractor = extractor if extractor is not None else JDRequirementExtractor()

    @property
    def dictionary_version(self) -> str:
        """Return the active Segment 1 skill vocabulary version."""
        return self._extractor.dictionary_version

    def _require_requirement(self, job_id: str, requirement_id: str) -> JobRequirement:
        req = self._repo.get_requirement(job_id, requirement_id)
        if req is None:
            raise NotFoundError(
                f"Requirement {requirement_id} not found for job {job_id}.",
                error_code="REQUIREMENT_NOT_FOUND",
                user_message="The requested job requirement was not found.",
                corrective_action="Refresh the job description view and try again.",
            )
        return req

    def ingest_job_description(
        self,
        raw_text: str,
        *,
        title: str | None = None,
        company: str | None = None,
    ) -> JobDescriptionWithRequirements:
        """Normalize untrusted JD text, extract requirements, and persist them atomically."""
        with operation_context():
            normalized_text = normalize_jd_text(raw_text)
            job_id = _new_id()
            job = JobDescription(
                job_id=job_id,
                title=title,
                company=company,
                raw_text=raw_text,
                normalized_text=normalized_text,
                created_at=_utc_now_iso(),
            )
            extracted = self._extractor.extract(normalized_text)
            requirements = tuple(
                JobRequirement(
                    requirement_id=_new_id(),
                    job_id=job_id,
                    canonical_skill_or_criterion=item.canonical_skill_or_criterion,
                    source_phrase=item.source_phrase,
                    category=item.category,
                    review_state=ReviewState.DETECTED,
                )
                for item in extracted
            )
            saved = self._repo.create_job_with_requirements(job, requirements)
            _logger.info(
                "Ingested job description and extracted requirements.",
                extra={
                    "entity": "job_description",
                    "job_id": job_id,
                    "requirement_count": len(requirements),
                    "vocab_version": self.dictionary_version,
                },
            )
            return saved

    def get_job_description(self, job_id: str) -> JobDescriptionWithRequirements:
        """Retrieve a job description and all associated requirements."""
        result = self._repo.get_job_with_requirements(job_id)
        if result is None:
            raise NotFoundError(
                f"Job description {job_id} not found.",
                error_code="JOB_NOT_FOUND",
                user_message="The requested job description was not found.",
                corrective_action="Select an existing job description or paste a new one.",
            )
        return result

    def list_job_descriptions(self) -> tuple[JobDescription, ...]:
        """List all stored job descriptions."""
        return self._repo.list_jobs()

    def confirm_requirement(self, job_id: str, requirement_id: str) -> JobRequirement:
        """Mark a detected or previously removed requirement as confirmed."""
        with operation_context():
            existing = self._require_requirement(job_id, requirement_id)
            updated = JobRequirement(
                requirement_id=existing.requirement_id,
                job_id=existing.job_id,
                canonical_skill_or_criterion=existing.canonical_skill_or_criterion,
                source_phrase=existing.source_phrase,
                category=existing.category,
                review_state=ReviewState.CONFIRMED,
            )
            self._repo.update_requirement(updated)
            _logger.info(
                "Updated requirement review state.",
                extra={
                    "entity": "job_requirement",
                    "job_id": job_id,
                    "requirement_id": requirement_id,
                    "review_state": updated.review_state.value,
                },
            )
            return updated

    def remove_requirement(self, job_id: str, requirement_id: str) -> JobRequirement:
        """Soft-remove a requirement so false positives are excluded from matching."""
        with operation_context():
            existing = self._require_requirement(job_id, requirement_id)
            updated = JobRequirement(
                requirement_id=existing.requirement_id,
                job_id=existing.job_id,
                canonical_skill_or_criterion=existing.canonical_skill_or_criterion,
                source_phrase=existing.source_phrase,
                category=existing.category,
                review_state=ReviewState.REMOVED,
            )
            self._repo.update_requirement(updated)
            _logger.info(
                "Updated requirement review state.",
                extra={
                    "entity": "job_requirement",
                    "job_id": job_id,
                    "requirement_id": requirement_id,
                    "review_state": updated.review_state.value,
                },
            )
            return updated

    def update_requirement(
        self,
        job_id: str,
        requirement_id: str,
        *,
        canonical_skill_or_criterion: str,
        category: str,
        source_phrase: str | None = None,
    ) -> JobRequirement:
        """Edit requirement details; promotes detected items to confirmed."""
        with operation_context():
            existing = self._require_requirement(job_id, requirement_id)
            next_state = (
                ReviewState.USER_ADDED
                if existing.review_state is ReviewState.USER_ADDED
                else ReviewState.CONFIRMED
            )
            updated = JobRequirement(
                requirement_id=existing.requirement_id,
                job_id=existing.job_id,
                canonical_skill_or_criterion=canonical_skill_or_criterion,
                source_phrase=(
                    source_phrase if source_phrase is not None else existing.source_phrase
                ),
                category=category,
                review_state=next_state,
            )
            self._repo.update_requirement(updated)
            _logger.info(
                "Edited job requirement.",
                extra={
                    "entity": "job_requirement",
                    "job_id": job_id,
                    "requirement_id": requirement_id,
                    "review_state": updated.review_state.value,
                },
            )
            return updated

    def add_requirement(
        self,
        job_id: str,
        *,
        canonical_skill_or_criterion: str,
        category: str,
        source_phrase: str | None = None,
    ) -> JobRequirement:
        """Add a missed role requirement manually with review_state='user_added'."""
        with operation_context():
            # Verify parent JD exists.
            self.get_job_description(job_id)
            requirement = JobRequirement(
                requirement_id=_new_id(),
                job_id=job_id,
                canonical_skill_or_criterion=canonical_skill_or_criterion,
                source_phrase=source_phrase or canonical_skill_or_criterion,
                category=category,
                review_state=ReviewState.USER_ADDED,
            )
            saved = self._repo.add_requirement(requirement)
            _logger.info(
                "Added user job requirement.",
                extra={
                    "entity": "job_requirement",
                    "job_id": job_id,
                    "requirement_id": saved.requirement_id,
                    "review_state": saved.review_state.value,
                },
            )
            return saved

    def delete_job_description(self, job_id: str) -> None:
        """Manually delete a job description and all associated requirements."""
        with operation_context():
            if not self._repo.delete_job(job_id):
                raise NotFoundError(
                    f"Job description {job_id} not found.",
                    error_code="JOB_NOT_FOUND",
                    user_message="The requested job description was not found.",
                )
            _logger.info(
                "Deleted job description.",
                extra={"entity": "job_description", "job_id": job_id},
            )
