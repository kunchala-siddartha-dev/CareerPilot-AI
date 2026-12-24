"""Parameterized SQLite repository for ResumeDocument metadata and extracted text."""

from __future__ import annotations

import sqlite3

from careerpilot.domain.resume_models import ResumeDocument, ResumeStatus
from careerpilot.foundation.exceptions import StorageError
from careerpilot.repositories.sqlite_db import SQLiteDatabase


class SQLiteResumeRepository:
    """Data-access layer for resume_documents using 100% parameterized SQL."""

    def __init__(self, database: SQLiteDatabase) -> None:
        self._db = database

    def create_resume(self, document: ResumeDocument) -> ResumeDocument:
        """Persist a new ResumeDocument record."""
        with self._db.transaction() as conn:
            try:
                conn.execute(
                    """
                    INSERT INTO resume_documents (
                        resume_id, candidate_id, safe_storage_ref, original_ext,
                        file_size_bytes, page_count, extracted_text, status, created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        document.resume_id,
                        document.candidate_id,
                        document.safe_storage_ref,
                        document.original_ext,
                        document.file_size_bytes,
                        document.page_count,
                        document.extracted_text,
                        document.status.value,
                        document.created_at,
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise StorageError(
                    "Resume document could not be saved due to a constraint error.",
                    error_code="STORAGE_CONSTRAINT_ERROR",
                    cause=exc,
                ) from exc
        return document

    def get_resume(self, resume_id: str) -> ResumeDocument | None:
        """Fetch a single ResumeDocument by ID, or None if not found."""
        with self._db.connect() as conn:
            row = conn.execute(
                """
                SELECT resume_id, candidate_id, safe_storage_ref, original_ext,
                       file_size_bytes, page_count, extracted_text, status, created_at
                FROM resume_documents
                WHERE resume_id = ?
                """,
                (resume_id,),
            ).fetchone()
        return self._row_to_document(row) if row is not None else None

    def list_resumes(self, candidate_id: str) -> tuple[ResumeDocument, ...]:
        """List all resume documents belonging to a candidate."""
        with self._db.connect() as conn:
            rows = conn.execute(
                """
                SELECT resume_id, candidate_id, safe_storage_ref, original_ext,
                       file_size_bytes, page_count, extracted_text, status, created_at
                FROM resume_documents
                WHERE candidate_id = ?
                ORDER BY created_at DESC, resume_id ASC
                """,
                (candidate_id,),
            ).fetchall()
        return tuple(self._row_to_document(row) for row in rows)

    def delete_resume(self, resume_id: str) -> bool:
        """Delete a ResumeDocument record by ID. Returns True if deleted."""
        with self._db.transaction() as conn:
            cursor = conn.execute(
                "DELETE FROM resume_documents WHERE resume_id = ?",
                (resume_id,),
            )
            return cursor.rowcount > 0

    @staticmethod
    def _row_to_document(row: sqlite3.Row) -> ResumeDocument:
        return ResumeDocument(
            resume_id=str(row["resume_id"]),
            candidate_id=str(row["candidate_id"]),
            safe_storage_ref=str(row["safe_storage_ref"]),
            original_ext=str(row["original_ext"]),
            file_size_bytes=int(row["file_size_bytes"]),
            page_count=int(row["page_count"]),
            extracted_text=str(row["extracted_text"]),
            status=ResumeStatus(str(row["status"])),
            created_at=str(row["created_at"]),
        )
