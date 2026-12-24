"""Public interface for CareerPilot AI persistence repositories."""

from careerpilot.repositories.draft_repository import SQLiteDraftRepository
from careerpilot.repositories.improvement_repository import SQLiteImprovementRepository
from careerpilot.repositories.jd_repository import SQLiteJobDescriptionRepository
from careerpilot.repositories.profile_repository import SQLiteProfileRepository
from careerpilot.repositories.resume_repository import SQLiteResumeRepository
from careerpilot.repositories.sqlite_db import MIGRATIONS, SchemaMigration, SQLiteDatabase

__all__ = [
    "MIGRATIONS",
    "SQLiteDatabase",
    "SQLiteDraftRepository",
    "SQLiteImprovementRepository",
    "SQLiteJobDescriptionRepository",
    "SQLiteProfileRepository",
    "SQLiteResumeRepository",
    "SchemaMigration",
]
