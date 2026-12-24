"""SQLite connection manager and idempotent versioned schema migrations."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from careerpilot.foundation.exceptions import StorageError


@dataclass(frozen=True, slots=True)
class SchemaMigration:
    """Single immutable SQLite schema migration."""

    version: int
    name: str
    statements: tuple[str, ...]


MIGRATIONS: tuple[SchemaMigration, ...] = (
    SchemaMigration(
        version=1,
        name="initial_candidate_profile_schema",
        statements=(
            """
            CREATE TABLE IF NOT EXISTS candidate_profiles (
                candidate_id TEXT PRIMARY KEY,
                full_name TEXT NOT NULL,
                email TEXT NOT NULL,
                phone TEXT,
                location TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS education_records (
                education_id TEXT PRIMARY KEY,
                candidate_id TEXT NOT NULL,
                institution TEXT NOT NULL,
                qualification TEXT NOT NULL,
                field TEXT NOT NULL,
                start_date TEXT NOT NULL,
                end_date TEXT,
                result TEXT,
                FOREIGN KEY (candidate_id)
                    REFERENCES candidate_profiles (candidate_id)
                    ON DELETE CASCADE
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_education_candidate_id
                ON education_records (candidate_id)
            """,
            """
            CREATE TABLE IF NOT EXISTS experience_records (
                experience_id TEXT PRIMARY KEY,
                candidate_id TEXT NOT NULL,
                employer TEXT NOT NULL,
                title TEXT NOT NULL,
                start_date TEXT NOT NULL,
                end_date TEXT,
                responsibilities TEXT NOT NULL DEFAULT '',
                achievements TEXT NOT NULL DEFAULT '',
                FOREIGN KEY (candidate_id)
                    REFERENCES candidate_profiles (candidate_id)
                    ON DELETE CASCADE
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_experience_candidate_id
                ON experience_records (candidate_id)
            """,
            """
            CREATE TABLE IF NOT EXISTS project_records (
                project_id TEXT PRIMARY KEY,
                candidate_id TEXT NOT NULL,
                name TEXT NOT NULL,
                description TEXT NOT NULL,
                technologies_json TEXT NOT NULL DEFAULT '[]',
                dates TEXT,
                evidence_notes TEXT NOT NULL DEFAULT '',
                FOREIGN KEY (candidate_id)
                    REFERENCES candidate_profiles (candidate_id)
                    ON DELETE CASCADE
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_project_candidate_id
                ON project_records (candidate_id)
            """,
            """
            CREATE TABLE IF NOT EXISTS candidate_skills (
                skill_id TEXT PRIMARY KEY,
                candidate_id TEXT NOT NULL,
                canonical_skill TEXT NOT NULL,
                proficiency TEXT,
                source TEXT NOT NULL CHECK (source IN ('profile', 'resume')),
                FOREIGN KEY (candidate_id)
                    REFERENCES candidate_profiles (candidate_id)
                    ON DELETE CASCADE,
                UNIQUE (candidate_id, canonical_skill COLLATE NOCASE, source)
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_skill_candidate_id
                ON candidate_skills (candidate_id)
            """,
        ),
    ),
    SchemaMigration(
        version=2,
        name="add_resume_documents_table",
        statements=(
            """
            CREATE TABLE IF NOT EXISTS resume_documents (
                resume_id TEXT PRIMARY KEY,
                candidate_id TEXT NOT NULL,
                safe_storage_ref TEXT NOT NULL UNIQUE,
                original_ext TEXT NOT NULL CHECK (original_ext IN ('.pdf', '.docx')),
                file_size_bytes INTEGER NOT NULL CHECK (file_size_bytes > 0),
                page_count INTEGER NOT NULL CHECK (page_count >= 0),
                extracted_text TEXT NOT NULL,
                status TEXT NOT NULL CHECK (status IN ('processed')),
                created_at TEXT NOT NULL,
                FOREIGN KEY (candidate_id)
                    REFERENCES candidate_profiles (candidate_id)
                    ON DELETE CASCADE
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_resume_candidate_id
                ON resume_documents (candidate_id)
            """,
        ),
    ),
    SchemaMigration(
        version=3,
        name="add_job_description_tables",
        statements=(
            """
            CREATE TABLE IF NOT EXISTS job_descriptions (
                job_id TEXT PRIMARY KEY,
                title TEXT,
                company TEXT,
                raw_text TEXT NOT NULL,
                normalized_text TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS job_requirements (
                requirement_id TEXT PRIMARY KEY,
                job_id TEXT NOT NULL,
                canonical_skill_or_criterion TEXT NOT NULL,
                source_phrase TEXT NOT NULL,
                category TEXT NOT NULL,
                review_state TEXT NOT NULL
                    CHECK (review_state IN ('detected', 'confirmed', 'removed', 'user_added')),
                FOREIGN KEY (job_id)
                    REFERENCES job_descriptions (job_id)
                    ON DELETE CASCADE
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_jd_req_job_id
                ON job_requirements (job_id)
            """,
        ),
    ),
    SchemaMigration(
        version=4,
        name="add_improvement_suggestions_table",
        statements=(
            """
            CREATE TABLE IF NOT EXISTS improvement_suggestions (
                suggestion_id TEXT PRIMARY KEY,
                job_id TEXT NOT NULL,
                resume_id TEXT NOT NULL,
                target_section TEXT NOT NULL,
                proposed_wording TEXT NOT NULL,
                rationale TEXT NOT NULL,
                source_evidence_ref TEXT NOT NULL
                    CHECK (length(trim(source_evidence_ref)) > 0),
                status TEXT NOT NULL
                    CHECK (status IN ('pending', 'accepted', 'edited', 'rejected')),
                requires_metric_confirmation INTEGER NOT NULL DEFAULT 0,
                FOREIGN KEY (job_id)
                    REFERENCES job_descriptions (job_id)
                    ON DELETE CASCADE,
                FOREIGN KEY (resume_id)
                    REFERENCES resume_documents (resume_id)
                    ON DELETE CASCADE
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_suggestions_job_resume
                ON improvement_suggestions (job_id, resume_id)
            """,
        ),
    ),
    SchemaMigration(
        version=5,
        name="add_application_drafts_table",
        statements=(
            """
            CREATE TABLE IF NOT EXISTS application_drafts (
                draft_id TEXT PRIMARY KEY,
                candidate_id TEXT NOT NULL,
                job_id TEXT NOT NULL,
                resume_id TEXT NOT NULL,
                safe_export_ref TEXT NOT NULL UNIQUE,
                approved_suggestion_ids_json TEXT NOT NULL DEFAULT '[]',
                submission_status TEXT NOT NULL
                    CHECK (submission_status IN ('draft', 'submitted_manually')),
                submitted_at TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY (candidate_id)
                    REFERENCES candidate_profiles (candidate_id)
                    ON DELETE CASCADE,
                FOREIGN KEY (job_id)
                    REFERENCES job_descriptions (job_id)
                    ON DELETE CASCADE,
                FOREIGN KEY (resume_id)
                    REFERENCES resume_documents (resume_id)
                    ON DELETE CASCADE
            )
            """,
            """
            CREATE INDEX IF NOT EXISTS idx_drafts_candidate_id
                ON application_drafts (candidate_id)
            """,
        ),
    ),
)


class SQLiteDatabase:
    """Manages SQLite connections, foreign-key enforcement, and schema migrations."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path.resolve()

    @property
    def db_path(self) -> Path:
        """Return the resolved path to the SQLite database file."""
        return self._db_path

    def initialize(self) -> None:
        """Ensure parent directory exists and apply all pending schema migrations."""
        try:
            self._db_path.parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise StorageError(
                "Failed to create database directory.",
                error_code="STORAGE_INIT_ERROR",
                cause=exc,
            ) from exc

        with self.transaction() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version INTEGER PRIMARY KEY,
                    name TEXT NOT NULL,
                    applied_at TEXT NOT NULL
                )
                """
            )
            rows = conn.execute("SELECT version FROM schema_migrations").fetchall()
            applied_versions = {int(row["version"]) for row in rows}

            for migration in MIGRATIONS:
                if migration.version in applied_versions:
                    continue
                for statement in migration.statements:
                    conn.execute(statement)
                conn.execute(
                    """
                    INSERT INTO schema_migrations (version, name, applied_at)
                    VALUES (?, ?, ?)
                    """,
                    (migration.version, migration.name, datetime.now(UTC).isoformat()),
                )

    def applied_migrations(self) -> tuple[int, ...]:
        """Return applied schema migration version numbers in ascending order."""
        with self.connect() as conn:
            rows = conn.execute("SELECT version FROM schema_migrations ORDER BY version").fetchall()
            return tuple(int(row["version"]) for row in rows)

    def _open_connection(self) -> sqlite3.Connection:
        try:
            conn = sqlite3.connect(str(self._db_path), timeout=5.0)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute("PRAGMA busy_timeout = 5000")
            conn.execute("PRAGMA journal_mode = WAL")
            return conn
        except sqlite3.Error as exc:
            raise StorageError(
                "Failed to open SQLite database connection.",
                error_code="STORAGE_CONNECTION_ERROR",
                cause=exc,
            ) from exc

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        """Yield a read-ready SQLite connection and always close it cleanly."""
        conn = self._open_connection()
        try:
            yield conn
        except sqlite3.Error as exc:
            raise StorageError(
                "SQLite read operation failed.",
                error_code="STORAGE_READ_ERROR",
                cause=exc,
            ) from exc
        finally:
            conn.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Yield a transactional SQLite connection (commit on success, rollback on error)."""
        conn = self._open_connection()
        try:
            yield conn
            conn.commit()
        except sqlite3.IntegrityError:
            conn.rollback()
            raise
        except sqlite3.Error as exc:
            conn.rollback()
            raise StorageError(
                "SQLite write operation failed.",
                error_code="STORAGE_WRITE_ERROR",
                cause=exc,
            ) from exc
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()
