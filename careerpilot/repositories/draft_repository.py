"""Parameterized SQLite repository for exported application drafts."""

from __future__ import annotations

import json
import sqlite3

from careerpilot.domain.application_prep import ApplicationDraft, SubmissionStatus
from careerpilot.foundation.exceptions import StorageError
from careerpilot.repositories.sqlite_db import SQLiteDatabase


class SQLiteDraftRepository:
    """Data-access layer for application_drafts using 100% parameterized SQL."""

    def __init__(self, database: SQLiteDatabase) -> None:
        self._db = database

    def create_draft(self, draft: ApplicationDraft) -> ApplicationDraft:
        """Persist a new ApplicationDraft metadata record."""
        approved_json = json.dumps(list(draft.approved_suggestion_ids), ensure_ascii=False)
        with self._db.transaction() as conn:
            try:
                conn.execute(
                    """
                    INSERT INTO application_drafts (
                        draft_id, candidate_id, job_id, resume_id, safe_export_ref,
                        approved_suggestion_ids_json, submission_status, submitted_at, created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        draft.draft_id,
                        draft.candidate_id,
                        draft.job_id,
                        draft.resume_id,
                        draft.safe_export_ref,
                        approved_json,
                        draft.submission_status.value,
                        draft.submitted_at,
                        draft.created_at,
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise StorageError(
                    "Application draft could not be saved due to a constraint error.",
                    error_code="STORAGE_CONSTRAINT_ERROR",
                    cause=exc,
                ) from exc
        return draft

    def get_draft(self, draft_id: str) -> ApplicationDraft | None:
        """Fetch an ApplicationDraft by ID."""
        with self._db.connect() as conn:
            row = conn.execute(
                """
                SELECT draft_id, candidate_id, job_id, resume_id, safe_export_ref,
                       approved_suggestion_ids_json, submission_status, submitted_at, created_at
                FROM application_drafts
                WHERE draft_id = ?
                """,
                (draft_id,),
            ).fetchone()
        return self._row_to_draft(row) if row is not None else None

    def list_drafts(self, candidate_id: str) -> tuple[ApplicationDraft, ...]:
        """List all exported application drafts for a candidate."""
        with self._db.connect() as conn:
            rows = conn.execute(
                """
                SELECT draft_id, candidate_id, job_id, resume_id, safe_export_ref,
                       approved_suggestion_ids_json, submission_status, submitted_at, created_at
                FROM application_drafts
                WHERE candidate_id = ?
                ORDER BY created_at DESC, draft_id ASC
                """,
                (candidate_id,),
            ).fetchall()
        return tuple(self._row_to_draft(row) for row in rows)

    def mark_submitted_manually(self, draft_id: str, *, submitted_at: str) -> bool:
        """Record manual candidate submission confirmation."""
        with self._db.transaction() as conn:
            cursor = conn.execute(
                """
                UPDATE application_drafts
                SET submission_status = 'submitted_manually', submitted_at = ?
                WHERE draft_id = ?
                """,
                (submitted_at, draft_id),
            )
            return cursor.rowcount > 0

    def delete_draft(self, draft_id: str) -> bool:
        """Delete an application draft record."""
        with self._db.transaction() as conn:
            cursor = conn.execute(
                "DELETE FROM application_drafts WHERE draft_id = ?",
                (draft_id,),
            )
            return cursor.rowcount > 0

    @staticmethod
    def _row_to_draft(row: sqlite3.Row) -> ApplicationDraft:
        raw_ids = str(row["approved_suggestion_ids_json"])
        try:
            parsed = json.loads(raw_ids)
        except json.JSONDecodeError as exc:
            raise StorageError(
                "Stored approved_suggestion_ids payload is corrupt.",
                error_code="STORAGE_CORRUPT_DATA",
                cause=exc,
            ) from exc
        if not isinstance(parsed, list) or not all(isinstance(item, str) for item in parsed):
            raise StorageError(
                "Stored approved_suggestion_ids payload has invalid schema.",
                error_code="STORAGE_CORRUPT_DATA",
            )
        return ApplicationDraft(
            draft_id=str(row["draft_id"]),
            candidate_id=str(row["candidate_id"]),
            job_id=str(row["job_id"]),
            resume_id=str(row["resume_id"]),
            safe_export_ref=str(row["safe_export_ref"]),
            approved_suggestion_ids=tuple(parsed),
            submission_status=SubmissionStatus(str(row["submission_status"])),
            submitted_at=str(row["submitted_at"]) if row["submitted_at"] is not None else None,
            created_at=str(row["created_at"]),
        )
