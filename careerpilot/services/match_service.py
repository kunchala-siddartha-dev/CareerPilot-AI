"""Application service orchestrating deterministic resume-to-job matching."""

from __future__ import annotations

from careerpilot.domain.matching import MatchingEngine, MatchReport
from careerpilot.foundation.exceptions import NotFoundError, ValidationError
from careerpilot.foundation.logging import get_logger, operation_context
from careerpilot.repositories.jd_repository import SQLiteJobDescriptionRepository
from careerpilot.repositories.profile_repository import SQLiteProfileRepository
from careerpilot.repositories.resume_repository import SQLiteResumeRepository

_logger = get_logger(__name__)


class MatchService:
    """Loads stored candidate, resume, and JD data and produces a deterministic MatchReport."""

    def __init__(
        self,
        *,
        profile_repository: SQLiteProfileRepository,
        resume_repository: SQLiteResumeRepository,
        jd_repository: SQLiteJobDescriptionRepository,
        engine: MatchingEngine | None = None,
    ) -> None:
        self._profile_repo = profile_repository
        self._resume_repo = resume_repository
        self._jd_repo = jd_repository
        self._engine = engine if engine is not None else MatchingEngine()

    def match_candidate_to_job(
        self,
        *,
        candidate_id: str,
        resume_id: str,
        job_id: str,
    ) -> MatchReport:
        """Run deterministic skill evidence matching for a stored candidate, resume, and JD."""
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

            report = self._engine.match(job_data, full_profile, resume)
            _logger.info(
                "Completed deterministic resume-to-job match.",
                extra={
                    "entity": "match_report",
                    "candidate_id": candidate_id,
                    "resume_id": resume_id,
                    "job_id": job_id,
                    "coverage_status": report.coverage_status.value,
                    "matched_count": report.matched_count,
                    "partial_count": report.partial_count,
                    "missing_count": report.missing_count,
                    "vocab_version": report.vocab_version,
                },
            )
            return report
