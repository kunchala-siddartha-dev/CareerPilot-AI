"""Parameterized SQLite repository for job descriptions and reviewable requirements."""

from __future__ import annotations

import sqlite3

from careerpilot.domain.jd_models import (
    JobDescription,
    JobDescriptionWithRequirements,
    JobRequirement,
    ReviewState,
)
from careerpilot.foundation.exceptions import StorageError
from careerpilot.repositories.sqlite_db import SQLiteDatabase


class SQLiteJobDescriptionRepository:
    """Data-access layer for job descriptions and requirements using parameterized SQL."""

    def __init__(self, database: SQLiteDatabase) -> None:
        self._db = database

    def create_job_with_requirements(
        self,
        job: JobDescription,
        requirements: tuple[JobRequirement, ...],
    ) -> JobDescriptionWithRequirements:
        """Persist a JobDescription and its extracted requirements atomically."""
        with self._db.transaction() as conn:
            try:
                conn.execute(
                    """
                    INSERT INTO job_descriptions (
                        job_id, title, company, raw_text, normalized_text, created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        job.job_id,
                        job.title,
                        job.company,
                        job.raw_text,
                        job.normalized_text,
                        job.created_at,
                    ),
                )
                for req in requirements:
                    conn.execute(
                        """
                        INSERT INTO job_requirements (
                            requirement_id, job_id, canonical_skill_or_criterion,
                            source_phrase, category, review_state
                        )
                        VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (
                            req.requirement_id,
                            req.job_id,
                            req.canonical_skill_or_criterion,
                            req.source_phrase,
                            req.category,
                            req.review_state.value,
                        ),
                    )
            except sqlite3.IntegrityError as exc:
                raise StorageError(
                    "Job description could not be saved due to a constraint error.",
                    error_code="STORAGE_CONSTRAINT_ERROR",
                    cause=exc,
                ) from exc
        return JobDescriptionWithRequirements(job=job, requirements=requirements)

    def get_job_with_requirements(self, job_id: str) -> JobDescriptionWithRequirements | None:
        """Fetch a JobDescription together with all requirements, or None if missing."""
        with self._db.connect() as conn:
            job_row = conn.execute(
                """
                SELECT job_id, title, company, raw_text, normalized_text, created_at
                FROM job_descriptions
                WHERE job_id = ?
                """,
                (job_id,),
            ).fetchone()
            if job_row is None:
                return None

            req_rows = conn.execute(
                """
                SELECT requirement_id, job_id, canonical_skill_or_criterion,
                       source_phrase, category, review_state
                FROM job_requirements
                WHERE job_id = ?
                ORDER BY rowid ASC
                """,
                (job_id,),
            ).fetchall()

        return JobDescriptionWithRequirements(
            job=self._row_to_job(job_row),
            requirements=tuple(self._row_to_requirement(row) for row in req_rows),
        )

    def list_jobs(self) -> tuple[JobDescription, ...]:
        """List all stored job descriptions newest first."""
        with self._db.connect() as conn:
            rows = conn.execute(
                """
                SELECT job_id, title, company, raw_text, normalized_text, created_at
                FROM job_descriptions
                ORDER BY created_at DESC, job_id ASC
                """
            ).fetchall()
        return tuple(self._row_to_job(row) for row in rows)

    def delete_job(self, job_id: str) -> bool:
        """Delete a JobDescription and cascade-delete all associated requirements."""
        with self._db.transaction() as conn:
            cursor = conn.execute(
                "DELETE FROM job_descriptions WHERE job_id = ?",
                (job_id,),
            )
            return cursor.rowcount > 0

    def get_requirement(self, job_id: str, requirement_id: str) -> JobRequirement | None:
        """Fetch a single JobRequirement scoped strictly to its parent job_id."""
        with self._db.connect() as conn:
            row = conn.execute(
                """
                SELECT requirement_id, job_id, canonical_skill_or_criterion,
                       source_phrase, category, review_state
                FROM job_requirements
                WHERE job_id = ? AND requirement_id = ?
                """,
                (job_id, requirement_id),
            ).fetchone()
        return self._row_to_requirement(row) if row is not None else None

    def add_requirement(self, requirement: JobRequirement) -> JobRequirement:
        """Persist a new JobRequirement row."""
        with self._db.transaction() as conn:
            try:
                conn.execute(
                    """
                    INSERT INTO job_requirements (
                        requirement_id, job_id, canonical_skill_or_criterion,
                        source_phrase, category, review_state
                    )
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        requirement.requirement_id,
                        requirement.job_id,
                        requirement.canonical_skill_or_criterion,
                        requirement.source_phrase,
                        requirement.category,
                        requirement.review_state.value,
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise StorageError(
                    "Job requirement could not be saved due to a constraint error.",
                    error_code="STORAGE_CONSTRAINT_ERROR",
                    cause=exc,
                ) from exc
        return requirement

    def update_requirement(self, requirement: JobRequirement) -> bool:
        """Update an existing JobRequirement scoped strictly to its parent job_id."""
        with self._db.transaction() as conn:
            cursor = conn.execute(
                """
                UPDATE job_requirements
                SET canonical_skill_or_criterion = ?,
                    source_phrase = ?,
                    category = ?,
                    review_state = ?
                WHERE job_id = ? AND requirement_id = ?
                """,
                (
                    requirement.canonical_skill_or_criterion,
                    requirement.source_phrase,
                    requirement.category,
                    requirement.review_state.value,
                    requirement.job_id,
                    requirement.requirement_id,
                ),
            )
            return cursor.rowcount > 0

    @staticmethod
    def _row_to_job(row: sqlite3.Row) -> JobDescription:
        return JobDescription(
            job_id=str(row["job_id"]),
            title=str(row["title"]) if row["title"] is not None else None,
            company=str(row["company"]) if row["company"] is not None else None,
            raw_text=str(row["raw_text"]),
            normalized_text=str(row["normalized_text"]),
            created_at=str(row["created_at"]),
        )

    @staticmethod
    def _row_to_requirement(row: sqlite3.Row) -> JobRequirement:
        return JobRequirement(
            requirement_id=str(row["requirement_id"]),
            job_id=str(row["job_id"]),
            canonical_skill_or_criterion=str(row["canonical_skill_or_criterion"]),
            source_phrase=str(row["source_phrase"]),
            category=str(row["category"]),
            review_state=ReviewState(str(row["review_state"])),
        )
