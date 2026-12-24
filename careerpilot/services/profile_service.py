"""Application service coordinating candidate profile validation, storage, and safe logging."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from careerpilot.domain.profile_models import (
    CandidateProfile,
    CandidateSkill,
    EducationRecord,
    ExperienceRecord,
    FullCandidateProfile,
    ProjectRecord,
    SkillSource,
)
from careerpilot.foundation.exceptions import NotFoundError
from careerpilot.foundation.logging import get_logger, operation_context
from careerpilot.repositories.profile_repository import SQLiteProfileRepository

_logger = get_logger(__name__)


def _new_id() -> str:
    return uuid.uuid4().hex


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


class ProfileService:
    """High-level candidate profile workflows with strict validation and PII-free logging."""

    def __init__(self, repository: SQLiteProfileRepository) -> None:
        self._repo = repository

    def _require_profile_exists(self, candidate_id: str) -> CandidateProfile:
        profile = self._repo.get_profile(candidate_id)
        if profile is None:
            raise NotFoundError(
                f"Candidate profile {candidate_id} not found.",
                error_code="PROFILE_NOT_FOUND",
                user_message="The requested candidate profile was not found.",
                corrective_action="Create a new profile or select an existing profile.",
            )
        return profile

    # ------------------------------------------------------------------
    # Profile lifecycle
    # ------------------------------------------------------------------

    def create_profile(
        self,
        *,
        full_name: str,
        email: str,
        phone: str | None = None,
        location: str | None = None,
    ) -> CandidateProfile:
        """Validate and persist a new candidate profile."""
        with operation_context():
            now = _utc_now_iso()
            profile = CandidateProfile(
                candidate_id=_new_id(),
                full_name=full_name,
                email=email,
                phone=phone,
                location=location,
                created_at=now,
                updated_at=now,
            )
            created = self._repo.create_profile(profile)
            _logger.info(
                "Created candidate profile.",
                extra={"entity": "profile", "candidate_id": created.candidate_id},
            )
            return created

    def get_profile(self, candidate_id: str) -> CandidateProfile:
        """Retrieve a candidate profile by ID or raise NotFoundError."""
        return self._require_profile_exists(candidate_id)

    def get_full_profile(self, candidate_id: str) -> FullCandidateProfile:
        """Retrieve a candidate profile together with all child evidence records."""
        full = self._repo.get_full_profile(candidate_id)
        if full is None:
            raise NotFoundError(
                f"Candidate profile {candidate_id} not found.",
                error_code="PROFILE_NOT_FOUND",
                user_message="The requested candidate profile was not found.",
                corrective_action="Create a new profile or select an existing profile.",
            )
        return full

    def list_profiles(self) -> tuple[CandidateProfile, ...]:
        """List all locally stored candidate profiles."""
        return self._repo.list_profiles()

    def update_profile(
        self,
        candidate_id: str,
        *,
        full_name: str,
        email: str,
        phone: str | None = None,
        location: str | None = None,
    ) -> CandidateProfile:
        """Validate and update an existing candidate profile."""
        with operation_context():
            existing = self._require_profile_exists(candidate_id)
            updated = CandidateProfile(
                candidate_id=existing.candidate_id,
                full_name=full_name,
                email=email,
                phone=phone,
                location=location,
                created_at=existing.created_at,
                updated_at=_utc_now_iso(),
            )
            if not self._repo.update_profile(updated):
                raise NotFoundError(
                    f"Candidate profile {candidate_id} not found during update.",
                    error_code="PROFILE_NOT_FOUND",
                    user_message="The requested candidate profile was not found.",
                )
            _logger.info(
                "Updated candidate profile.",
                extra={"entity": "profile", "candidate_id": updated.candidate_id},
            )
            return updated

    def delete_profile(self, candidate_id: str) -> None:
        """Delete a candidate profile and cascade-delete all associated records."""
        with operation_context():
            deleted = self._repo.delete_profile(candidate_id)
            if not deleted:
                raise NotFoundError(
                    f"Candidate profile {candidate_id} not found during delete.",
                    error_code="PROFILE_NOT_FOUND",
                    user_message="The requested candidate profile was not found.",
                )
            _logger.info(
                "Deleted candidate profile and cascading child records.",
                extra={"entity": "profile", "candidate_id": candidate_id},
            )

    def wipe_all_profiles(self) -> int:
        """Manually delete all stored candidate profiles and cascading child records."""
        with operation_context():
            count = self._repo.delete_all_profiles()
            _logger.info(
                "Wiped all candidate profiles.",
                extra={"entity": "profile", "deleted_count": count},
            )
            return count

    # ------------------------------------------------------------------
    # Education records
    # ------------------------------------------------------------------

    def add_education(
        self,
        candidate_id: str,
        *,
        institution: str,
        qualification: str,
        field: str,
        start_date: str,
        end_date: str | None = None,
        result: str | None = None,
    ) -> EducationRecord:
        """Validate and add an education record for a candidate."""
        with operation_context():
            self._require_profile_exists(candidate_id)
            record = EducationRecord(
                education_id=_new_id(),
                candidate_id=candidate_id,
                institution=institution,
                qualification=qualification,
                field=field,
                start_date=start_date,
                end_date=end_date,
                result=result,
            )
            created = self._repo.add_education(record)
            _logger.info(
                "Added education record.",
                extra={
                    "entity": "education",
                    "candidate_id": candidate_id,
                    "record_id": created.education_id,
                },
            )
            return created

    def update_education(
        self,
        candidate_id: str,
        education_id: str,
        *,
        institution: str,
        qualification: str,
        field: str,
        start_date: str,
        end_date: str | None = None,
        result: str | None = None,
    ) -> EducationRecord:
        """Validate and update an education record."""
        with operation_context():
            record = EducationRecord(
                education_id=education_id,
                candidate_id=candidate_id,
                institution=institution,
                qualification=qualification,
                field=field,
                start_date=start_date,
                end_date=end_date,
                result=result,
            )
            if not self._repo.update_education(record):
                raise NotFoundError(
                    f"Education record {education_id} not found.",
                    error_code="EDUCATION_NOT_FOUND",
                    user_message="The requested education record was not found.",
                )
            _logger.info(
                "Updated education record.",
                extra={
                    "entity": "education",
                    "candidate_id": candidate_id,
                    "record_id": education_id,
                },
            )
            return record

    def delete_education(self, education_id: str) -> None:
        """Delete a single education record."""
        with operation_context():
            if not self._repo.delete_education(education_id):
                raise NotFoundError(
                    f"Education record {education_id} not found.",
                    error_code="EDUCATION_NOT_FOUND",
                    user_message="The requested education record was not found.",
                )
            _logger.info(
                "Deleted education record.",
                extra={"entity": "education", "record_id": education_id},
            )

    # ------------------------------------------------------------------
    # Experience records
    # ------------------------------------------------------------------

    def add_experience(
        self,
        candidate_id: str,
        *,
        employer: str,
        title: str,
        start_date: str,
        end_date: str | None = None,
        responsibilities: str = "",
        achievements: str = "",
    ) -> ExperienceRecord:
        """Validate and add an experience record for a candidate."""
        with operation_context():
            self._require_profile_exists(candidate_id)
            record = ExperienceRecord(
                experience_id=_new_id(),
                candidate_id=candidate_id,
                employer=employer,
                title=title,
                start_date=start_date,
                end_date=end_date,
                responsibilities=responsibilities,
                achievements=achievements,
            )
            created = self._repo.add_experience(record)
            _logger.info(
                "Added experience record.",
                extra={
                    "entity": "experience",
                    "candidate_id": candidate_id,
                    "record_id": created.experience_id,
                },
            )
            return created

    def update_experience(
        self,
        candidate_id: str,
        experience_id: str,
        *,
        employer: str,
        title: str,
        start_date: str,
        end_date: str | None = None,
        responsibilities: str = "",
        achievements: str = "",
    ) -> ExperienceRecord:
        """Validate and update an experience record."""
        with operation_context():
            record = ExperienceRecord(
                experience_id=experience_id,
                candidate_id=candidate_id,
                employer=employer,
                title=title,
                start_date=start_date,
                end_date=end_date,
                responsibilities=responsibilities,
                achievements=achievements,
            )
            if not self._repo.update_experience(record):
                raise NotFoundError(
                    f"Experience record {experience_id} not found.",
                    error_code="EXPERIENCE_NOT_FOUND",
                    user_message="The requested experience record was not found.",
                )
            _logger.info(
                "Updated experience record.",
                extra={
                    "entity": "experience",
                    "candidate_id": candidate_id,
                    "record_id": experience_id,
                },
            )
            return record

    def delete_experience(self, experience_id: str) -> None:
        """Delete a single experience record."""
        with operation_context():
            if not self._repo.delete_experience(experience_id):
                raise NotFoundError(
                    f"Experience record {experience_id} not found.",
                    error_code="EXPERIENCE_NOT_FOUND",
                    user_message="The requested experience record was not found.",
                )
            _logger.info(
                "Deleted experience record.",
                extra={"entity": "experience", "record_id": experience_id},
            )

    # ------------------------------------------------------------------
    # Project records
    # ------------------------------------------------------------------

    def add_project(
        self,
        candidate_id: str,
        *,
        name: str,
        description: str,
        technologies: tuple[str, ...] | list[str] = (),
        dates: str | None = None,
        evidence_notes: str = "",
    ) -> ProjectRecord:
        """Validate and add a project record for a candidate."""
        with operation_context():
            self._require_profile_exists(candidate_id)
            record = ProjectRecord(
                project_id=_new_id(),
                candidate_id=candidate_id,
                name=name,
                description=description,
                technologies=tuple(technologies)
                if isinstance(technologies, (tuple, list))
                else technologies,
                dates=dates,
                evidence_notes=evidence_notes,
            )
            created = self._repo.add_project(record)
            _logger.info(
                "Added project record.",
                extra={
                    "entity": "project",
                    "candidate_id": candidate_id,
                    "record_id": created.project_id,
                },
            )
            return created

    def update_project(
        self,
        candidate_id: str,
        project_id: str,
        *,
        name: str,
        description: str,
        technologies: tuple[str, ...] | list[str] = (),
        dates: str | None = None,
        evidence_notes: str = "",
    ) -> ProjectRecord:
        """Validate and update a project record."""
        with operation_context():
            record = ProjectRecord(
                project_id=project_id,
                candidate_id=candidate_id,
                name=name,
                description=description,
                technologies=tuple(technologies)
                if isinstance(technologies, (tuple, list))
                else technologies,
                dates=dates,
                evidence_notes=evidence_notes,
            )
            if not self._repo.update_project(record):
                raise NotFoundError(
                    f"Project record {project_id} not found.",
                    error_code="PROJECT_NOT_FOUND",
                    user_message="The requested project record was not found.",
                )
            _logger.info(
                "Updated project record.",
                extra={
                    "entity": "project",
                    "candidate_id": candidate_id,
                    "record_id": project_id,
                },
            )
            return record

    def delete_project(self, project_id: str) -> None:
        """Delete a single project record."""
        with operation_context():
            if not self._repo.delete_project(project_id):
                raise NotFoundError(
                    f"Project record {project_id} not found.",
                    error_code="PROJECT_NOT_FOUND",
                    user_message="The requested project record was not found.",
                )
            _logger.info(
                "Deleted project record.",
                extra={"entity": "project", "record_id": project_id},
            )

    # ------------------------------------------------------------------
    # Skill records
    # ------------------------------------------------------------------

    def add_skill(
        self,
        candidate_id: str,
        *,
        canonical_skill: str,
        proficiency: str | None = None,
        source: SkillSource = SkillSource.PROFILE,
    ) -> CandidateSkill:
        """Validate and add a skill record for a candidate."""
        with operation_context():
            self._require_profile_exists(candidate_id)
            skill = CandidateSkill(
                skill_id=_new_id(),
                candidate_id=candidate_id,
                canonical_skill=canonical_skill,
                proficiency=proficiency,
                source=source,
            )
            created = self._repo.add_skill(skill)
            _logger.info(
                "Added candidate skill.",
                extra={
                    "entity": "skill",
                    "candidate_id": candidate_id,
                    "record_id": created.skill_id,
                    "source": created.source.value,
                },
            )
            return created

    def update_skill(
        self,
        candidate_id: str,
        skill_id: str,
        *,
        canonical_skill: str,
        proficiency: str | None = None,
        source: SkillSource = SkillSource.PROFILE,
    ) -> CandidateSkill:
        """Validate and update a candidate skill record."""
        with operation_context():
            skill = CandidateSkill(
                skill_id=skill_id,
                candidate_id=candidate_id,
                canonical_skill=canonical_skill,
                proficiency=proficiency,
                source=source,
            )
            if not self._repo.update_skill(skill):
                raise NotFoundError(
                    f"Candidate skill {skill_id} not found.",
                    error_code="SKILL_NOT_FOUND",
                    user_message="The requested skill entry was not found.",
                )
            _logger.info(
                "Updated candidate skill.",
                extra={
                    "entity": "skill",
                    "candidate_id": candidate_id,
                    "record_id": skill_id,
                    "source": skill.source.value,
                },
            )
            return skill

    def delete_skill(self, skill_id: str) -> None:
        """Delete a single candidate skill record."""
        with operation_context():
            if not self._repo.delete_skill(skill_id):
                raise NotFoundError(
                    f"Candidate skill {skill_id} not found.",
                    error_code="SKILL_NOT_FOUND",
                    user_message="The requested skill entry was not found.",
                )
            _logger.info(
                "Deleted candidate skill.",
                extra={"entity": "skill", "record_id": skill_id},
            )
