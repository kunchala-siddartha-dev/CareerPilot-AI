"""Application service for evidence-linked resume suggestions and approval workflow."""

from __future__ import annotations

from careerpilot.domain.gap_analysis import GapAnalyzer
from careerpilot.domain.improvements import (
    METRIC_PLACEHOLDER,
    ImprovementSuggestion,
    ResumeImprovementEngine,
    SuggestionStatus,
)
from careerpilot.domain.matching import MatchingEngine
from careerpilot.foundation.exceptions import NotFoundError, ValidationError
from careerpilot.foundation.logging import get_logger, operation_context
from careerpilot.repositories.improvement_repository import SQLiteImprovementRepository
from careerpilot.repositories.jd_repository import SQLiteJobDescriptionRepository
from careerpilot.repositories.profile_repository import SQLiteProfileRepository
from careerpilot.repositories.resume_repository import SQLiteResumeRepository

_logger = get_logger(__name__)


class ImprovementService:
    """Manages suggestion generation and explicit candidate approval without altering originals."""

    def __init__(
        self,
        *,
        improvement_repository: SQLiteImprovementRepository,
        profile_repository: SQLiteProfileRepository,
        resume_repository: SQLiteResumeRepository,
        jd_repository: SQLiteJobDescriptionRepository,
        matching_engine: MatchingEngine | None = None,
        gap_analyzer: GapAnalyzer | None = None,
        improvement_engine: ResumeImprovementEngine | None = None,
    ) -> None:
        self._repo = improvement_repository
        self._profile_repo = profile_repository
        self._resume_repo = resume_repository
        self._jd_repo = jd_repository
        self._matching_engine = matching_engine if matching_engine is not None else MatchingEngine()
        self._gap_analyzer = gap_analyzer if gap_analyzer is not None else GapAnalyzer()
        self._engine = (
            improvement_engine if improvement_engine is not None else ResumeImprovementEngine()
        )

    def _require_suggestion(self, suggestion_id: str) -> ImprovementSuggestion:
        item = self._repo.get_suggestion(suggestion_id)
        if item is None:
            raise NotFoundError(
                f"Improvement suggestion {suggestion_id} not found.",
                error_code="SUGGESTION_NOT_FOUND",
                user_message="The requested resume suggestion was not found.",
            )
        return item

    def generate_suggestions(
        self,
        *,
        candidate_id: str,
        resume_id: str,
        job_id: str,
    ) -> tuple[ImprovementSuggestion, ...]:
        """Generate and persist evidence-linked suggestions for review."""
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

            match_report = self._matching_engine.match(job_data, full_profile, resume)
            gap_report = self._gap_analyzer.analyze(match_report)
            generated = self._engine.generate(gap_report, full_profile, resume)
            saved = self._repo.replace_pending_suggestions(job_id, resume_id, generated)

            _logger.info(
                "Generated evidence-linked resume suggestions.",
                extra={
                    "entity": "improvement_suggestion",
                    "candidate_id": candidate_id,
                    "resume_id": resume_id,
                    "job_id": job_id,
                    "count": len(saved),
                },
            )
            return saved

    def list_suggestions(
        self,
        job_id: str,
        resume_id: str,
    ) -> tuple[ImprovementSuggestion, ...]:
        """List all suggestions for a job/resume pair."""
        return self._repo.list_suggestions(job_id, resume_id)

    def list_approved_suggestions(
        self,
        job_id: str,
        resume_id: str,
    ) -> tuple[ImprovementSuggestion, ...]:
        """List strictly accepted and edited suggestions (excludes pending and rejected)."""
        return self._repo.list_approved_suggestions(job_id, resume_id)

    def accept_suggestion(self, suggestion_id: str) -> ImprovementSuggestion:
        """Accept a suggestion without altering its original wording."""
        with operation_context():
            existing = self._require_suggestion(suggestion_id)
            updated = ImprovementSuggestion(
                suggestion_id=existing.suggestion_id,
                job_id=existing.job_id,
                resume_id=existing.resume_id,
                target_section=existing.target_section,
                proposed_wording=existing.proposed_wording,
                rationale=existing.rationale,
                source_evidence_ref=existing.source_evidence_ref,
                status=SuggestionStatus.ACCEPTED,
                requires_metric_confirmation=existing.requires_metric_confirmation,
            )
            self._repo.update_suggestion(updated)
            _logger.info(
                "Updated suggestion status.",
                extra={
                    "entity": "improvement_suggestion",
                    "suggestion_id": suggestion_id,
                    "status": updated.status.value,
                },
            )
            return updated

    def edit_suggestion(
        self,
        suggestion_id: str,
        *,
        proposed_wording: str,
    ) -> ImprovementSuggestion:
        """Save candidate-edited wording and mark status as 'edited'."""
        with operation_context():
            existing = self._require_suggestion(suggestion_id)
            still_needs_metric = METRIC_PLACEHOLDER in proposed_wording
            updated = ImprovementSuggestion(
                suggestion_id=existing.suggestion_id,
                job_id=existing.job_id,
                resume_id=existing.resume_id,
                target_section=existing.target_section,
                proposed_wording=proposed_wording,
                rationale=existing.rationale,
                source_evidence_ref=existing.source_evidence_ref,
                status=SuggestionStatus.EDITED,
                requires_metric_confirmation=still_needs_metric,
            )
            self._repo.update_suggestion(updated)
            _logger.info(
                "Edited and approved suggestion.",
                extra={
                    "entity": "improvement_suggestion",
                    "suggestion_id": suggestion_id,
                    "status": updated.status.value,
                },
            )
            return updated

    def reject_suggestion(self, suggestion_id: str) -> ImprovementSuggestion:
        """Reject a suggestion so it is excluded from draft exports."""
        with operation_context():
            existing = self._require_suggestion(suggestion_id)
            updated = ImprovementSuggestion(
                suggestion_id=existing.suggestion_id,
                job_id=existing.job_id,
                resume_id=existing.resume_id,
                target_section=existing.target_section,
                proposed_wording=existing.proposed_wording,
                rationale=existing.rationale,
                source_evidence_ref=existing.source_evidence_ref,
                status=SuggestionStatus.REJECTED,
                requires_metric_confirmation=existing.requires_metric_confirmation,
            )
            self._repo.update_suggestion(updated)
            _logger.info(
                "Updated suggestion status.",
                extra={
                    "entity": "improvement_suggestion",
                    "suggestion_id": suggestion_id,
                    "status": updated.status.value,
                },
            )
            return updated

    def delete_suggestion(self, suggestion_id: str) -> None:
        """Delete a suggestion record."""
        with operation_context():
            if not self._repo.delete_suggestion(suggestion_id):
                raise NotFoundError(
                    f"Improvement suggestion {suggestion_id} not found.",
                    error_code="SUGGESTION_NOT_FOUND",
                    user_message="The requested resume suggestion was not found.",
                )
            _logger.info(
                "Deleted suggestion.",
                extra={"entity": "improvement_suggestion", "suggestion_id": suggestion_id},
            )
