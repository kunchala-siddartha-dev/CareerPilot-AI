"""Parameterized SQLite repository for candidate profiles and child evidence records."""

from __future__ import annotations

import json
import sqlite3

from careerpilot.domain.profile_models import (
    CandidateProfile,
    CandidateSkill,
    EducationRecord,
    ExperienceRecord,
    FullCandidateProfile,
    ProjectRecord,
    SkillSource,
)
from careerpilot.foundation.exceptions import StorageError, ValidationError
from careerpilot.repositories.sqlite_db import SQLiteDatabase


class SQLiteProfileRepository:
    """Data-access layer for candidate profile records using 100% parameterized SQL."""

    def __init__(self, database: SQLiteDatabase) -> None:
        self._db = database

    # ------------------------------------------------------------------
    # CandidateProfile CRUD & cascading / wipe controls
    # ------------------------------------------------------------------

    def create_profile(self, profile: CandidateProfile) -> CandidateProfile:
        """Persist a new CandidateProfile."""
        with self._db.transaction() as conn:
            try:
                conn.execute(
                    """
                    INSERT INTO candidate_profiles (
                        candidate_id, full_name, email, phone, location, created_at, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        profile.candidate_id,
                        profile.full_name,
                        profile.email,
                        profile.phone,
                        profile.location,
                        profile.created_at,
                        profile.updated_at,
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise StorageError(
                    "Candidate profile record could not be created due to a constraint error.",
                    error_code="STORAGE_CONSTRAINT_ERROR",
                    cause=exc,
                ) from exc
        return profile

    def get_profile(self, candidate_id: str) -> CandidateProfile | None:
        """Fetch a single CandidateProfile by ID, or None if not found."""
        with self._db.connect() as conn:
            row = conn.execute(
                """
                SELECT candidate_id, full_name, email, phone, location, created_at, updated_at
                FROM candidate_profiles
                WHERE candidate_id = ?
                """,
                (candidate_id,),
            ).fetchone()
        return self._row_to_profile(row) if row is not None else None

    def list_profiles(self) -> tuple[CandidateProfile, ...]:
        """List all stored candidate profiles ordered by creation timestamp."""
        with self._db.connect() as conn:
            rows = conn.execute(
                """
                SELECT candidate_id, full_name, email, phone, location, created_at, updated_at
                FROM candidate_profiles
                ORDER BY created_at ASC, candidate_id ASC
                """
            ).fetchall()
        return tuple(self._row_to_profile(row) for row in rows)

    def update_profile(self, profile: CandidateProfile) -> bool:
        """Update an existing CandidateProfile. Returns True if a row was updated."""
        with self._db.transaction() as conn:
            cursor = conn.execute(
                """
                UPDATE candidate_profiles
                SET full_name = ?, email = ?, phone = ?, location = ?, updated_at = ?
                WHERE candidate_id = ?
                """,
                (
                    profile.full_name,
                    profile.email,
                    profile.phone,
                    profile.location,
                    profile.updated_at,
                    profile.candidate_id,
                ),
            )
            return cursor.rowcount > 0

    def delete_profile(self, candidate_id: str) -> bool:
        """Delete a CandidateProfile and cascade-delete all child evidence rows."""
        with self._db.transaction() as conn:
            cursor = conn.execute(
                "DELETE FROM candidate_profiles WHERE candidate_id = ?",
                (candidate_id,),
            )
            return cursor.rowcount > 0

    def delete_all_profiles(self) -> int:
        """Manually wipe all candidate profiles and cascading child records."""
        with self._db.transaction() as conn:
            cursor = conn.execute("DELETE FROM candidate_profiles")
            return max(cursor.rowcount, 0)

    def get_full_profile(self, candidate_id: str) -> FullCandidateProfile | None:
        """Load a candidate profile together with all child records in a single read."""
        with self._db.connect() as conn:
            profile_row = conn.execute(
                """
                SELECT candidate_id, full_name, email, phone, location, created_at, updated_at
                FROM candidate_profiles
                WHERE candidate_id = ?
                """,
                (candidate_id,),
            ).fetchone()
            if profile_row is None:
                return None

            edu_rows = conn.execute(
                """
                SELECT education_id, candidate_id, institution, qualification, field,
                       start_date, end_date, result
                FROM education_records
                WHERE candidate_id = ?
                ORDER BY start_date DESC, education_id ASC
                """,
                (candidate_id,),
            ).fetchall()
            exp_rows = conn.execute(
                """
                SELECT experience_id, candidate_id, employer, title, start_date, end_date,
                       responsibilities, achievements
                FROM experience_records
                WHERE candidate_id = ?
                ORDER BY start_date DESC, experience_id ASC
                """,
                (candidate_id,),
            ).fetchall()
            proj_rows = conn.execute(
                """
                SELECT project_id, candidate_id, name, description, technologies_json,
                       dates, evidence_notes
                FROM project_records
                WHERE candidate_id = ?
                ORDER BY name ASC, project_id ASC
                """,
                (candidate_id,),
            ).fetchall()
            skill_rows = conn.execute(
                """
                SELECT skill_id, candidate_id, canonical_skill, proficiency, source
                FROM candidate_skills
                WHERE candidate_id = ?
                ORDER BY canonical_skill COLLATE NOCASE ASC, source ASC
                """,
                (candidate_id,),
            ).fetchall()

        return FullCandidateProfile(
            profile=self._row_to_profile(profile_row),
            education=tuple(self._row_to_education(row) for row in edu_rows),
            experience=tuple(self._row_to_experience(row) for row in exp_rows),
            projects=tuple(self._row_to_project(row) for row in proj_rows),
            skills=tuple(self._row_to_skill(row) for row in skill_rows),
        )

    # ------------------------------------------------------------------
    # EducationRecord CRUD
    # ------------------------------------------------------------------

    def add_education(self, record: EducationRecord) -> EducationRecord:
        """Persist a new EducationRecord."""
        with self._db.transaction() as conn:
            try:
                conn.execute(
                    """
                    INSERT INTO education_records (
                        education_id, candidate_id, institution, qualification, field,
                        start_date, end_date, result
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        record.education_id,
                        record.candidate_id,
                        record.institution,
                        record.qualification,
                        record.field,
                        record.start_date,
                        record.end_date,
                        record.result,
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise StorageError(
                    "Education record could not be saved due to a constraint error.",
                    error_code="STORAGE_CONSTRAINT_ERROR",
                    cause=exc,
                ) from exc
        return record

    def get_education(self, education_id: str) -> EducationRecord | None:
        """Fetch an EducationRecord by ID."""
        with self._db.connect() as conn:
            row = conn.execute(
                """
                SELECT education_id, candidate_id, institution, qualification, field,
                       start_date, end_date, result
                FROM education_records
                WHERE education_id = ?
                """,
                (education_id,),
            ).fetchone()
        return self._row_to_education(row) if row is not None else None

    def list_education(self, candidate_id: str) -> tuple[EducationRecord, ...]:
        """List all education records for a candidate."""
        with self._db.connect() as conn:
            rows = conn.execute(
                """
                SELECT education_id, candidate_id, institution, qualification, field,
                       start_date, end_date, result
                FROM education_records
                WHERE candidate_id = ?
                ORDER BY start_date DESC, education_id ASC
                """,
                (candidate_id,),
            ).fetchall()
        return tuple(self._row_to_education(row) for row in rows)

    def update_education(self, record: EducationRecord) -> bool:
        """Update an existing EducationRecord."""
        with self._db.transaction() as conn:
            cursor = conn.execute(
                """
                UPDATE education_records
                SET institution = ?, qualification = ?, field = ?,
                    start_date = ?, end_date = ?, result = ?
                WHERE education_id = ? AND candidate_id = ?
                """,
                (
                    record.institution,
                    record.qualification,
                    record.field,
                    record.start_date,
                    record.end_date,
                    record.result,
                    record.education_id,
                    record.candidate_id,
                ),
            )
            return cursor.rowcount > 0

    def delete_education(self, education_id: str) -> bool:
        """Delete an EducationRecord by ID."""
        with self._db.transaction() as conn:
            cursor = conn.execute(
                "DELETE FROM education_records WHERE education_id = ?",
                (education_id,),
            )
            return cursor.rowcount > 0

    # ------------------------------------------------------------------
    # ExperienceRecord CRUD
    # ------------------------------------------------------------------

    def add_experience(self, record: ExperienceRecord) -> ExperienceRecord:
        """Persist a new ExperienceRecord."""
        with self._db.transaction() as conn:
            try:
                conn.execute(
                    """
                    INSERT INTO experience_records (
                        experience_id, candidate_id, employer, title, start_date, end_date,
                        responsibilities, achievements
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        record.experience_id,
                        record.candidate_id,
                        record.employer,
                        record.title,
                        record.start_date,
                        record.end_date,
                        record.responsibilities,
                        record.achievements,
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise StorageError(
                    "Experience record could not be saved due to a constraint error.",
                    error_code="STORAGE_CONSTRAINT_ERROR",
                    cause=exc,
                ) from exc
        return record

    def get_experience(self, experience_id: str) -> ExperienceRecord | None:
        """Fetch an ExperienceRecord by ID."""
        with self._db.connect() as conn:
            row = conn.execute(
                """
                SELECT experience_id, candidate_id, employer, title, start_date, end_date,
                       responsibilities, achievements
                FROM experience_records
                WHERE experience_id = ?
                """,
                (experience_id,),
            ).fetchone()
        return self._row_to_experience(row) if row is not None else None

    def list_experience(self, candidate_id: str) -> tuple[ExperienceRecord, ...]:
        """List all experience records for a candidate."""
        with self._db.connect() as conn:
            rows = conn.execute(
                """
                SELECT experience_id, candidate_id, employer, title, start_date, end_date,
                       responsibilities, achievements
                FROM experience_records
                WHERE candidate_id = ?
                ORDER BY start_date DESC, experience_id ASC
                """,
                (candidate_id,),
            ).fetchall()
        return tuple(self._row_to_experience(row) for row in rows)

    def update_experience(self, record: ExperienceRecord) -> bool:
        """Update an existing ExperienceRecord."""
        with self._db.transaction() as conn:
            cursor = conn.execute(
                """
                UPDATE experience_records
                SET employer = ?, title = ?, start_date = ?, end_date = ?,
                    responsibilities = ?, achievements = ?
                WHERE experience_id = ? AND candidate_id = ?
                """,
                (
                    record.employer,
                    record.title,
                    record.start_date,
                    record.end_date,
                    record.responsibilities,
                    record.achievements,
                    record.experience_id,
                    record.candidate_id,
                ),
            )
            return cursor.rowcount > 0

    def delete_experience(self, experience_id: str) -> bool:
        """Delete an ExperienceRecord by ID."""
        with self._db.transaction() as conn:
            cursor = conn.execute(
                "DELETE FROM experience_records WHERE experience_id = ?",
                (experience_id,),
            )
            return cursor.rowcount > 0

    # ------------------------------------------------------------------
    # ProjectRecord CRUD
    # ------------------------------------------------------------------

    def add_project(self, record: ProjectRecord) -> ProjectRecord:
        """Persist a new ProjectRecord."""
        technologies_json = json.dumps(list(record.technologies), ensure_ascii=False)
        with self._db.transaction() as conn:
            try:
                conn.execute(
                    """
                    INSERT INTO project_records (
                        project_id, candidate_id, name, description, technologies_json,
                        dates, evidence_notes
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        record.project_id,
                        record.candidate_id,
                        record.name,
                        record.description,
                        technologies_json,
                        record.dates,
                        record.evidence_notes,
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise StorageError(
                    "Project record could not be saved due to a constraint error.",
                    error_code="STORAGE_CONSTRAINT_ERROR",
                    cause=exc,
                ) from exc
        return record

    def get_project(self, project_id: str) -> ProjectRecord | None:
        """Fetch a ProjectRecord by ID."""
        with self._db.connect() as conn:
            row = conn.execute(
                """
                SELECT project_id, candidate_id, name, description, technologies_json,
                       dates, evidence_notes
                FROM project_records
                WHERE project_id = ?
                """,
                (project_id,),
            ).fetchone()
        return self._row_to_project(row) if row is not None else None

    def list_projects(self, candidate_id: str) -> tuple[ProjectRecord, ...]:
        """List all project records for a candidate."""
        with self._db.connect() as conn:
            rows = conn.execute(
                """
                SELECT project_id, candidate_id, name, description, technologies_json,
                       dates, evidence_notes
                FROM project_records
                WHERE candidate_id = ?
                ORDER BY name ASC, project_id ASC
                """,
                (candidate_id,),
            ).fetchall()
        return tuple(self._row_to_project(row) for row in rows)

    def update_project(self, record: ProjectRecord) -> bool:
        """Update an existing ProjectRecord."""
        technologies_json = json.dumps(list(record.technologies), ensure_ascii=False)
        with self._db.transaction() as conn:
            cursor = conn.execute(
                """
                UPDATE project_records
                SET name = ?, description = ?, technologies_json = ?,
                    dates = ?, evidence_notes = ?
                WHERE project_id = ? AND candidate_id = ?
                """,
                (
                    record.name,
                    record.description,
                    technologies_json,
                    record.dates,
                    record.evidence_notes,
                    record.project_id,
                    record.candidate_id,
                ),
            )
            return cursor.rowcount > 0

    def delete_project(self, project_id: str) -> bool:
        """Delete a ProjectRecord by ID."""
        with self._db.transaction() as conn:
            cursor = conn.execute(
                "DELETE FROM project_records WHERE project_id = ?",
                (project_id,),
            )
            return cursor.rowcount > 0

    # ------------------------------------------------------------------
    # CandidateSkill CRUD
    # ------------------------------------------------------------------

    def add_skill(self, skill: CandidateSkill) -> CandidateSkill:
        """Persist a new CandidateSkill."""
        with self._db.transaction() as conn:
            try:
                conn.execute(
                    """
                    INSERT INTO candidate_skills (
                        skill_id, candidate_id, canonical_skill, proficiency, source
                    )
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        skill.skill_id,
                        skill.candidate_id,
                        skill.canonical_skill,
                        skill.proficiency,
                        skill.source.value,
                    ),
                )
            except sqlite3.IntegrityError as exc:
                if "UNIQUE constraint failed" in str(exc):
                    raise ValidationError(
                        "Duplicate candidate skill for the same source.",
                        error_code="DUPLICATE_SKILL",
                        user_message="This skill is already listed for the selected source.",
                        corrective_action=(
                            "Update the existing skill entry instead of adding a duplicate."
                        ),
                        cause=exc,
                    ) from exc
                raise StorageError(
                    "Skill record could not be saved due to a constraint error.",
                    error_code="STORAGE_CONSTRAINT_ERROR",
                    cause=exc,
                ) from exc
        return skill

    def get_skill(self, skill_id: str) -> CandidateSkill | None:
        """Fetch a CandidateSkill by ID."""
        with self._db.connect() as conn:
            row = conn.execute(
                """
                SELECT skill_id, candidate_id, canonical_skill, proficiency, source
                FROM candidate_skills
                WHERE skill_id = ?
                """,
                (skill_id,),
            ).fetchone()
        return self._row_to_skill(row) if row is not None else None

    def list_skills(self, candidate_id: str) -> tuple[CandidateSkill, ...]:
        """List all skills for a candidate."""
        with self._db.connect() as conn:
            rows = conn.execute(
                """
                SELECT skill_id, candidate_id, canonical_skill, proficiency, source
                FROM candidate_skills
                WHERE candidate_id = ?
                ORDER BY canonical_skill COLLATE NOCASE ASC, source ASC
                """,
                (candidate_id,),
            ).fetchall()
        return tuple(self._row_to_skill(row) for row in rows)

    def update_skill(self, skill: CandidateSkill) -> bool:
        """Update an existing CandidateSkill."""
        with self._db.transaction() as conn:
            try:
                cursor = conn.execute(
                    """
                    UPDATE candidate_skills
                    SET canonical_skill = ?, proficiency = ?, source = ?
                    WHERE skill_id = ? AND candidate_id = ?
                    """,
                    (
                        skill.canonical_skill,
                        skill.proficiency,
                        skill.source.value,
                        skill.skill_id,
                        skill.candidate_id,
                    ),
                )
            except sqlite3.IntegrityError as exc:
                if "UNIQUE constraint failed" in str(exc):
                    raise ValidationError(
                        "Duplicate candidate skill for the same source.",
                        error_code="DUPLICATE_SKILL",
                        user_message="This skill is already listed for the selected source.",
                        corrective_action=(
                            "Choose a distinct skill name or update the existing row."
                        ),
                        cause=exc,
                    ) from exc
                raise StorageError(
                    "Skill record could not be updated due to a constraint error.",
                    error_code="STORAGE_CONSTRAINT_ERROR",
                    cause=exc,
                ) from exc
            return cursor.rowcount > 0

    def delete_skill(self, skill_id: str) -> bool:
        """Delete a CandidateSkill by ID."""
        with self._db.transaction() as conn:
            cursor = conn.execute(
                "DELETE FROM candidate_skills WHERE skill_id = ?",
                (skill_id,),
            )
            return cursor.rowcount > 0

    # ------------------------------------------------------------------
    # Row mappers
    # ------------------------------------------------------------------

    @staticmethod
    def _row_to_profile(row: sqlite3.Row) -> CandidateProfile:
        return CandidateProfile(
            candidate_id=str(row["candidate_id"]),
            full_name=str(row["full_name"]),
            email=str(row["email"]),
            phone=str(row["phone"]) if row["phone"] is not None else None,
            location=str(row["location"]) if row["location"] is not None else None,
            created_at=str(row["created_at"]),
            updated_at=str(row["updated_at"]),
        )

    @staticmethod
    def _row_to_education(row: sqlite3.Row) -> EducationRecord:
        return EducationRecord(
            education_id=str(row["education_id"]),
            candidate_id=str(row["candidate_id"]),
            institution=str(row["institution"]),
            qualification=str(row["qualification"]),
            field=str(row["field"]),
            start_date=str(row["start_date"]),
            end_date=str(row["end_date"]) if row["end_date"] is not None else None,
            result=str(row["result"]) if row["result"] is not None else None,
        )

    @staticmethod
    def _row_to_experience(row: sqlite3.Row) -> ExperienceRecord:
        return ExperienceRecord(
            experience_id=str(row["experience_id"]),
            candidate_id=str(row["candidate_id"]),
            employer=str(row["employer"]),
            title=str(row["title"]),
            start_date=str(row["start_date"]),
            end_date=str(row["end_date"]) if row["end_date"] is not None else None,
            responsibilities=str(row["responsibilities"]),
            achievements=str(row["achievements"]),
        )

    @staticmethod
    def _row_to_project(row: sqlite3.Row) -> ProjectRecord:
        raw_json = str(row["technologies_json"])
        try:
            parsed = json.loads(raw_json)
        except json.JSONDecodeError as exc:
            raise StorageError(
                "Stored project technologies payload is corrupt.",
                error_code="STORAGE_CORRUPT_DATA",
                cause=exc,
            ) from exc
        if not isinstance(parsed, list) or not all(isinstance(item, str) for item in parsed):
            raise StorageError(
                "Stored project technologies payload has invalid schema.",
                error_code="STORAGE_CORRUPT_DATA",
            )
        return ProjectRecord(
            project_id=str(row["project_id"]),
            candidate_id=str(row["candidate_id"]),
            name=str(row["name"]),
            description=str(row["description"]),
            technologies=tuple(parsed),
            dates=str(row["dates"]) if row["dates"] is not None else None,
            evidence_notes=str(row["evidence_notes"]),
        )

    @staticmethod
    def _row_to_skill(row: sqlite3.Row) -> CandidateSkill:
        return CandidateSkill(
            skill_id=str(row["skill_id"]),
            candidate_id=str(row["candidate_id"]),
            canonical_skill=str(row["canonical_skill"]),
            proficiency=str(row["proficiency"]) if row["proficiency"] is not None else None,
            source=SkillSource(str(row["source"])),
        )
