"""Application composition root wiring repositories, storage, and services."""

from __future__ import annotations

from dataclasses import dataclass

from careerpilot.domain import GapAnalyzer, load_default_vocabulary
from careerpilot.foundation import Settings, ensure_runtime_dirs
from careerpilot.infrastructure import LocalFileStore
from careerpilot.repositories import (
    SQLiteDatabase,
    SQLiteDraftRepository,
    SQLiteImprovementRepository,
    SQLiteJobDescriptionRepository,
    SQLiteProfileRepository,
    SQLiteResumeRepository,
)
from careerpilot.services import (
    ApplicationPrepService,
    ImprovementService,
    JobDescriptionService,
    MatchService,
    ProfileService,
    ResumeService,
)


@dataclass(frozen=True, slots=True)
class AppContext:
    """Single dependency container passed to UI pages (keeps pages decoupled from SQLite)."""

    settings: Settings
    vocab_version: str
    profile_service: ProfileService
    resume_service: ResumeService
    jd_service: JobDescriptionService
    match_service: MatchService
    improvement_service: ImprovementService
    prep_service: ApplicationPrepService
    gap_analyzer: GapAnalyzer


def build_app_context(settings: Settings) -> AppContext:
    """Initialize runtime directories, SQLite migrations, and all application services."""
    ensure_runtime_dirs(settings)
    db = SQLiteDatabase(settings.resolved_db_path)
    db.initialize()

    uploads_dir = settings.data_dir / "uploads"
    exports_dir = settings.data_dir / "exports"

    profile_repo = SQLiteProfileRepository(db)
    resume_repo = SQLiteResumeRepository(db)
    jd_repo = SQLiteJobDescriptionRepository(db)
    improvement_repo = SQLiteImprovementRepository(db)
    draft_repo = SQLiteDraftRepository(db)
    file_store = LocalFileStore(uploads_dir)
    vocab = load_default_vocabulary()

    return AppContext(
        settings=settings,
        vocab_version=vocab.dictionary_version,
        profile_service=ProfileService(profile_repo),
        resume_service=ResumeService(
            resume_repository=resume_repo,
            profile_repository=profile_repo,
            file_store=file_store,
            max_upload_size_mb=settings.max_upload_size_mb,
            max_upload_pages=settings.max_upload_pages,
        ),
        jd_service=JobDescriptionService(jd_repo),
        match_service=MatchService(
            profile_repository=profile_repo,
            resume_repository=resume_repo,
            jd_repository=jd_repo,
        ),
        improvement_service=ImprovementService(
            improvement_repository=improvement_repo,
            profile_repository=profile_repo,
            resume_repository=resume_repo,
            jd_repository=jd_repo,
        ),
        prep_service=ApplicationPrepService(
            draft_repository=draft_repo,
            profile_repository=profile_repo,
            resume_repository=resume_repo,
            jd_repository=jd_repo,
            improvement_repository=improvement_repo,
            exports_dir=exports_dir,
        ),
        gap_analyzer=GapAnalyzer(),
    )
