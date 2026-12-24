"""Integration tests for JD persistence, review/override workflow, and cascading deletes."""

from __future__ import annotations

from pathlib import Path

import pytest

from careerpilot.domain import CATEGORY_OTHER, ReviewState
from careerpilot.foundation.exceptions import NotFoundError
from careerpilot.repositories import SQLiteDatabase, SQLiteJobDescriptionRepository
from careerpilot.services import JobDescriptionService


def _build_service(tmp_path: Path) -> tuple[SQLiteDatabase, JobDescriptionService]:
    db = SQLiteDatabase(tmp_path / "jd" / "careerpilot.db")
    db.initialize()
    return db, JobDescriptionService(SQLiteJobDescriptionRepository(db))


@pytest.mark.integration
def test_ingest_review_edit_add_remove_and_delete_jd(tmp_path: Path) -> None:
    db, service = _build_service(tmp_path)
    assert db.applied_migrations() == (1, 2, 3, 4, 5)

    saved = service.ingest_job_description(
        "• 4+ years of experience in Python, Postgres, and Docker\n• Bachelor's degree required",
        title="Backend Engineer",
        company="Acme Labs",
    )
    assert saved.job.title == "Backend Engineer"
    assert saved.job.company == "Acme Labs"
    assert len(saved.requirements) >= 4
    assert all(req.review_state is ReviewState.DETECTED for req in saved.requirements)

    by_name = {req.canonical_skill_or_criterion: req for req in saved.requirements}
    python_req = by_name["Python"]
    docker_req = by_name["Docker"]
    pg_req = by_name["PostgreSQL"]

    # Confirm Python, remove Docker, edit PostgreSQL label.
    confirmed = service.confirm_requirement(saved.job.job_id, python_req.requirement_id)
    assert confirmed.review_state is ReviewState.CONFIRMED

    removed = service.remove_requirement(saved.job.job_id, docker_req.requirement_id)
    assert removed.review_state is ReviewState.REMOVED

    edited = service.update_requirement(
        saved.job.job_id,
        pg_req.requirement_id,
        canonical_skill_or_criterion="PostgreSQL 16",
        category=pg_req.category,
    )
    assert edited.canonical_skill_or_criterion == "PostgreSQL 16"
    assert edited.review_state is ReviewState.CONFIRMED

    # Add a missed custom requirement.
    added = service.add_requirement(
        saved.job.job_id,
        canonical_skill_or_criterion="On-call rotation",
        category=CATEGORY_OTHER,
    )
    assert added.review_state is ReviewState.USER_ADDED

    reloaded = service.get_job_description(saved.job.job_id)
    active_names = {req.canonical_skill_or_criterion for req in reloaded.active_requirements}
    assert "Python" in active_names
    assert "PostgreSQL 16" in active_names
    assert "On-call rotation" in active_names
    assert "Docker" not in active_names

    assert len(service.list_job_descriptions()) == 1

    # Cascade delete removes JD and all requirements.
    service.delete_job_description(saved.job.job_id)
    with pytest.raises(NotFoundError):
        service.get_job_description(saved.job.job_id)
    with db.connect() as conn:
        req_count = int(conn.execute("SELECT COUNT(*) FROM job_requirements").fetchone()[0])
        assert req_count == 0


@pytest.mark.integration
def test_cross_job_requirement_mutation_is_rejected(tmp_path: Path) -> None:
    _, service = _build_service(tmp_path)
    jd1 = service.ingest_job_description("Python and Docker required.")
    jd2 = service.ingest_job_description("Java and Kubernetes required.")

    req_from_jd1 = jd1.requirements[0]
    with pytest.raises(NotFoundError):
        service.confirm_requirement(jd2.job.job_id, req_from_jd1.requirement_id)
    with pytest.raises(NotFoundError):
        service.remove_requirement(jd2.job.job_id, req_from_jd1.requirement_id)
