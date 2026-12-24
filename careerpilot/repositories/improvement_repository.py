"""Parameterized SQLite repository for resume improvement suggestions."""

from __future__ import annotations

import sqlite3

from careerpilot.domain.improvements import (
    APPROVED_SUGGESTION_STATUSES,
    ImprovementSuggestion,
    SuggestionStatus,
)
from careerpilot.foundation.exceptions import StorageError
from careerpilot.repositories.sqlite_db import SQLiteDatabase


class SQLiteImprovementRepository:
    """Data-access layer for improvement_suggestions using 100% parameterized SQL."""

    def __init__(self, database: SQLiteDatabase) -> None:
        self._db = database

    def replace_pending_suggestions(
        self,
        job_id: str,
        resume_id: str,
        suggestions: tuple[ImprovementSuggestion, ...],
    ) -> tuple[ImprovementSuggestion, ...]:
        """Insert or refresh pending suggestions for a (job_id, resume_id) pair.

        Preserves any suggestions already reviewed (accepted/edited/rejected).
        """
        with self._db.transaction() as conn:
            conn.execute(
                """
                DELETE FROM improvement_suggestions
                WHERE job_id = ? AND resume_id = ? AND status = 'pending'
                """,
                (job_id, resume_id),
            )
            existing_rows = conn.execute(
                """
                SELECT suggestion_id FROM improvement_suggestions
                WHERE job_id = ? AND resume_id = ?
                """,
                (job_id, resume_id),
            ).fetchall()
            preserved_ids = {str(row["suggestion_id"]) for row in existing_rows}

            try:
                for item in suggestions:
                    if item.suggestion_id in preserved_ids:
                        continue
                    conn.execute(
                        """
                        INSERT INTO improvement_suggestions (
                            suggestion_id, job_id, resume_id, target_section,
                            proposed_wording, rationale, source_evidence_ref,
                            status, requires_metric_confirmation
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            item.suggestion_id,
                            item.job_id,
                            item.resume_id,
                            item.target_section,
                            item.proposed_wording,
                            item.rationale,
                            item.source_evidence_ref,
                            item.status.value,
                            1 if item.requires_metric_confirmation else 0,
                        ),
                    )
            except sqlite3.IntegrityError as exc:
                raise StorageError(
                    "Improvement suggestions could not be saved due to a constraint error.",
                    error_code="STORAGE_CONSTRAINT_ERROR",
                    cause=exc,
                ) from exc

        return self.list_suggestions(job_id, resume_id)

    def get_suggestion(self, suggestion_id: str) -> ImprovementSuggestion | None:
        """Fetch a single ImprovementSuggestion by ID."""
        with self._db.connect() as conn:
            row = conn.execute(
                """
                SELECT suggestion_id, job_id, resume_id, target_section,
                       proposed_wording, rationale, source_evidence_ref,
                       status, requires_metric_confirmation
                FROM improvement_suggestions
                WHERE suggestion_id = ?
                """,
                (suggestion_id,),
            ).fetchone()
        return self._row_to_suggestion(row) if row is not None else None

    def list_suggestions(
        self,
        job_id: str,
        resume_id: str,
    ) -> tuple[ImprovementSuggestion, ...]:
        """List all suggestions for a (job_id, resume_id) pair in stable order."""
        with self._db.connect() as conn:
            rows = conn.execute(
                """
                SELECT suggestion_id, job_id, resume_id, target_section,
                       proposed_wording, rationale, source_evidence_ref,
                       status, requires_metric_confirmation
                FROM improvement_suggestions
                WHERE job_id = ? AND resume_id = ?
                ORDER BY target_section ASC, suggestion_id ASC
                """,
                (job_id, resume_id),
            ).fetchall()
        return tuple(self._row_to_suggestion(row) for row in rows)

    def list_approved_suggestions(
        self,
        job_id: str,
        resume_id: str,
    ) -> tuple[ImprovementSuggestion, ...]:
        """Return strictly accepted and edited suggestions (excludes pending/rejected)."""
        all_items = self.list_suggestions(job_id, resume_id)
        return tuple(item for item in all_items if item.status in APPROVED_SUGGESTION_STATUSES)

    def update_suggestion(self, suggestion: ImprovementSuggestion) -> bool:
        """Update wording and status of an existing suggestion."""
        with self._db.transaction() as conn:
            cursor = conn.execute(
                """
                UPDATE improvement_suggestions
                SET proposed_wording = ?, status = ?, requires_metric_confirmation = ?
                WHERE suggestion_id = ?
                """,
                (
                    suggestion.proposed_wording,
                    suggestion.status.value,
                    1 if suggestion.requires_metric_confirmation else 0,
                    suggestion.suggestion_id,
                ),
            )
            return cursor.rowcount > 0

    def delete_suggestion(self, suggestion_id: str) -> bool:
        """Delete a single suggestion record."""
        with self._db.transaction() as conn:
            cursor = conn.execute(
                "DELETE FROM improvement_suggestions WHERE suggestion_id = ?",
                (suggestion_id,),
            )
            return cursor.rowcount > 0

    @staticmethod
    def _row_to_suggestion(row: sqlite3.Row) -> ImprovementSuggestion:
        return ImprovementSuggestion(
            suggestion_id=str(row["suggestion_id"]),
            job_id=str(row["job_id"]),
            resume_id=str(row["resume_id"]),
            target_section=str(row["target_section"]),
            proposed_wording=str(row["proposed_wording"]),
            rationale=str(row["rationale"]),
            source_evidence_ref=str(row["source_evidence_ref"]),
            status=SuggestionStatus(str(row["status"])),
            requires_metric_confirmation=bool(row["requires_metric_confirmation"]),
        )
