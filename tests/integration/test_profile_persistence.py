"""Integration tests for SQLite migrations, CRUD lifecycle, and cascading deletes."""

from __future__ import annotations

from pathlib import Path

import pytest

from careerpilot.domain import SkillSource
from careerpilot.foundation.exceptions import NotFoundError, ValidationError
from careerpilot.repositories import SQLiteDatabase, SQLiteProfileRepository
from careerpilot.services import ProfileService


def _build_service(tmp_path: Path) -> tuple[SQLiteDatabase, ProfileService]:
    db = SQLiteDatabase(tmp_path / "data" / "careerpilot.db")
    db.initialize()
    repo = SQLiteProfileRepository(db)
    return db, ProfileService(repo)


@pytest.mark.integration
def test_migrations_are_idempotent(tmp_path: Path) -> None:
    db, _ = _build_service(tmp_path)
    assert db.applied_migrations() == (1, 2, 3, 4, 5)

    # Running initialize repeatedly must not fail or duplicate migration rows.
    db.initialize()
    assert db.applied_migrations() == (1, 2, 3, 4, 5)


@pytest.mark.integration
def test_full_crud_lifecycle_for_profile_and_child_records(tmp_path: Path) -> None:
    _, service = _build_service(tmp_path)

    profile = service.create_profile(
        full_name="Ada Lovelace",
        email="ADA@example.com",
        phone="+44 20 7946 0958",
        location="London, UK",
    )
    assert profile.email == "ada@example.com"
    assert len(service.list_profiles()) == 1

    updated_profile = service.update_profile(
        profile.candidate_id,
        full_name="Augusta Ada King",
        email="ada.king@example.com",
        phone=None,
        location="Surrey, UK",
    )
    assert updated_profile.full_name == "Augusta Ada King"
    assert updated_profile.phone is None
    assert updated_profile.created_at == profile.created_at

    edu = service.add_education(
        profile.candidate_id,
        institution="University of London",
        qualification="B.Sc.",
        field="Mathematics",
        start_date="2018-09",
        end_date="2021-06",
        result="First Class",
    )
    edu = service.update_education(
        profile.candidate_id,
        edu.education_id,
        institution="University of London",
        qualification="B.Sc. (Hons)",
        field="Mathematics & Computing",
        start_date="2018-09",
        end_date="2021-06",
        result="First Class",
    )
    assert edu.qualification == "B.Sc. (Hons)"

    exp = service.add_experience(
        profile.candidate_id,
        employer="Analytical Engines Ltd",
        title="Software Engineer",
        start_date="2021-07",
        end_date=None,
        responsibilities="Designed deterministic computation pipelines.",
        achievements="Published annotated algorithm reference.",
    )
    exp = service.update_experience(
        profile.candidate_id,
        exp.experience_id,
        employer="Analytical Engines Ltd",
        title="Senior Software Engineer",
        start_date="2021-07",
        end_date="2025-12",
        responsibilities="Led pipeline architecture.",
        achievements="Reduced runtime overhead.",
    )
    assert exp.title == "Senior Software Engineer"

    proj = service.add_project(
        profile.candidate_id,
        name="Bernoulli Solver",
        description="Deterministic sequence computation engine.",
        technologies=["Python", "SQLite", "python"],
        dates="2024",
        evidence_notes="Verified unit tests included.",
    )
    proj = service.update_project(
        profile.candidate_id,
        proj.project_id,
        name="Bernoulli Solver v2",
        description="Expanded solver with CLI interface.",
        technologies=["Python", "SQLite", "pytest"],
        dates="2024-2025",
        evidence_notes="Repository archived locally.",
    )
    assert proj.technologies == ("Python", "SQLite", "pytest")

    skill = service.add_skill(
        profile.candidate_id,
        canonical_skill="Python",
        proficiency="Advanced",
        source=SkillSource.PROFILE,
    )
    # Same skill name is allowed when source differs (profile vs resume).
    resume_skill = service.add_skill(
        profile.candidate_id,
        canonical_skill="Python",
        proficiency=None,
        source=SkillSource.RESUME,
    )
    # Duplicate (case-insensitive) for same source must raise ValidationError.
    with pytest.raises(ValidationError) as exc_info:
        service.add_skill(
            profile.candidate_id,
            canonical_skill="python",
            source=SkillSource.PROFILE,
        )
    assert exc_info.value.error_code == "DUPLICATE_SKILL"

    skill = service.update_skill(
        profile.candidate_id,
        skill.skill_id,
        canonical_skill="Python",
        proficiency="Expert",
        source=SkillSource.PROFILE,
    )
    assert skill.proficiency == "Expert"

    full = service.get_full_profile(profile.candidate_id)
    assert full.profile.full_name == "Augusta Ada King"
    assert len(full.education) == 1
    assert len(full.experience) == 1
    assert len(full.projects) == 1
    assert len(full.skills) == 2

    # Individual deletes work cleanly.
    service.delete_skill(resume_skill.skill_id)
    service.delete_project(proj.project_id)
    service.delete_experience(exp.experience_id)
    service.delete_education(edu.education_id)

    empty_full = service.get_full_profile(profile.candidate_id)
    assert empty_full.education == ()
    assert empty_full.experience == ()
    assert empty_full.projects == ()
    assert len(empty_full.skills) == 1


@pytest.mark.integration
def test_cascading_delete_and_manual_wipe_remove_all_child_rows(tmp_path: Path) -> None:
    db, service = _build_service(tmp_path)

    p1 = service.create_profile(full_name="Candidate One", email="one@example.com")
    p2 = service.create_profile(full_name="Candidate Two", email="two@example.com")
    for p in (p1, p2):
        service.add_education(
            p.candidate_id,
            institution="Uni",
            qualification="BS",
            field="CS",
            start_date="2020-01",
        )
        service.add_experience(
            p.candidate_id,
            employer="Corp",
            title="Dev",
            start_date="2022-01",
        )
        service.add_project(
            p.candidate_id,
            name="App",
            description="Sample project.",
            technologies=["Python"],
        )
        service.add_skill(p.candidate_id, canonical_skill="Python")

    # Delete p1 — cascade must remove all p1 child records, leaving p2 intact.
    service.delete_profile(p1.candidate_id)
    with pytest.raises(NotFoundError):
        service.get_profile(p1.candidate_id)

    with db.connect() as conn:
        for table in (
            "candidate_profiles",
            "education_records",
            "experience_records",
            "project_records",
            "candidate_skills",
        ):
            count = int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])  # noqa: S608
            assert count == 1, f"Expected 1 remaining row in {table}, found {count}"

    # Full manual wipe removes remaining profile and all child rows.
    deleted = service.wipe_all_profiles()
    assert deleted == 1
    with db.connect() as conn:
        for table in (
            "candidate_profiles",
            "education_records",
            "experience_records",
            "project_records",
            "candidate_skills",
        ):
            count = int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])  # noqa: S608
            assert count == 0, f"Expected 0 remaining rows in {table}, found {count}"


@pytest.mark.integration
def test_missing_records_raise_not_found(tmp_path: Path) -> None:
    _, service = _build_service(tmp_path)

    with pytest.raises(NotFoundError):
        service.get_profile("missing-id")
    with pytest.raises(NotFoundError):
        service.get_full_profile("missing-id")
    with pytest.raises(NotFoundError):
        service.delete_profile("missing-id")
    with pytest.raises(NotFoundError):
        service.add_education(
            "missing-id",
            institution="Uni",
            qualification="BS",
            field="CS",
            start_date="2020-01",
        )
    with pytest.raises(NotFoundError):
        service.delete_education("missing-edu")
    with pytest.raises(NotFoundError):
        service.delete_experience("missing-exp")
    with pytest.raises(NotFoundError):
        service.delete_project("missing-proj")
    with pytest.raises(NotFoundError):
        service.delete_skill("missing-skill")
