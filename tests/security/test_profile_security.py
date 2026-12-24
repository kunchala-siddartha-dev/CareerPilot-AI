"""Security tests for SQL injection neutrality, PII-free logging, and safe errors."""

from __future__ import annotations

import io
import json
import logging
from pathlib import Path

import pytest

from careerpilot.domain import SkillSource
from careerpilot.foundation.exceptions import StorageError, to_safe_error
from careerpilot.foundation.logging import JsonLogFormatter, PIIRedactionFilter
from careerpilot.repositories import SQLiteDatabase, SQLiteProfileRepository
from careerpilot.services import ProfileService


def _build_service(tmp_path: Path) -> tuple[SQLiteDatabase, ProfileService]:
    db = SQLiteDatabase(tmp_path / "sec" / "careerpilot.db")
    db.initialize()
    return db, ProfileService(SQLiteProfileRepository(db))


@pytest.mark.security
def test_sql_injection_payloads_are_stored_as_inert_text(tmp_path: Path) -> None:
    db, service = _build_service(tmp_path)

    payload_name = "Robert'); DROP TABLE candidate_profiles; --"
    payload_inst = "' OR '1'='1'; DELETE FROM education_records; --"
    payload_desc = "'; UNION SELECT sql FROM sqlite_master; --"
    payload_skill = "Python'); DROP TABLE candidate_skills; --"

    profile = service.create_profile(
        full_name=payload_name,
        email="bobby.tables@example.com",
        location="'; DROP TABLE experience_records; --",
    )
    edu = service.add_education(
        profile.candidate_id,
        institution=payload_inst,
        qualification="B.Sc.",
        field="CS",
        start_date="2020-01",
    )
    proj = service.add_project(
        profile.candidate_id,
        name="Proj'; --",
        description=payload_desc,
        technologies=[payload_skill],
        evidence_notes=payload_inst,
    )
    skill = service.add_skill(
        profile.candidate_id,
        canonical_skill=payload_skill,
        source=SkillSource.PROFILE,
    )

    # All tables must remain intact and values must round-trip verbatim.
    fetched = service.get_full_profile(profile.candidate_id)
    assert fetched.profile.full_name == payload_name
    assert fetched.education[0].institution == payload_inst
    assert fetched.education[0].education_id == edu.education_id
    assert fetched.projects[0].description == payload_desc
    assert fetched.projects[0].technologies == (payload_skill,)
    assert fetched.projects[0].project_id == proj.project_id
    assert fetched.skills[0].canonical_skill == payload_skill
    assert fetched.skills[0].skill_id == skill.skill_id

    # Lookup with injection string must not match existing records.
    repo = SQLiteProfileRepository(db)
    assert repo.get_profile("' OR '1'='1") is None


@pytest.mark.security
def test_profile_service_logs_contain_zero_candidate_pii(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    _, service = _build_service(tmp_path)

    sentinel_name = "Zaphod Sentinel Beeblebrox"
    sentinel_email = "zaphod.sentinel@example.org"
    sentinel_phone = "+1-555-867-5309"
    sentinel_location = "Betelgeuse Seven"
    sentinel_employer = "Sirius Cybernetics Corp"
    sentinel_notes = "Secret project note xyz-9988"

    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.addFilter(PIIRedactionFilter())
    handler.setFormatter(JsonLogFormatter())

    service_logger = logging.getLogger("careerpilot.services.profile_service")
    previous_level = service_logger.level
    service_logger.setLevel(logging.INFO)
    service_logger.addHandler(handler)
    try:
        with caplog.at_level(logging.INFO, logger="careerpilot.services.profile_service"):
            profile = service.create_profile(
                full_name=sentinel_name,
                email=sentinel_email,
                phone=sentinel_phone,
                location=sentinel_location,
            )
            service.update_profile(
                profile.candidate_id,
                full_name=sentinel_name,
                email=sentinel_email,
                phone=sentinel_phone,
                location=sentinel_location,
            )
            exp = service.add_experience(
                profile.candidate_id,
                employer=sentinel_employer,
                title="Chief Architect",
                start_date="2023-01",
                responsibilities=sentinel_notes,
            )
            service.delete_experience(exp.experience_id)
            service.delete_profile(profile.candidate_id)
    finally:
        service_logger.removeHandler(handler)
        service_logger.setLevel(previous_level)

    assert len(caplog.records) >= 5
    # Verify raw records (even before redaction filter) contain zero PII.
    raw_records_text = "\n".join(
        json.dumps(
            {"msg": record.getMessage(), "args": str(record.args), "keys": repr(record.__dict__)}
        )
        for record in caplog.records
    )
    serialized_logs = stream.getvalue()

    for sentinel in (
        sentinel_name,
        sentinel_email,
        sentinel_phone,
        sentinel_location,
        sentinel_employer,
        sentinel_notes,
    ):
        assert sentinel not in raw_records_text, f"Raw log record contained PII: {sentinel!r}"
        assert sentinel not in serialized_logs, f"Formatted log contained PII: {sentinel!r}"

    # Verify structured JSON format and non-empty operation IDs stamped inside operation_context.
    lines = serialized_logs.splitlines()
    assert len(lines) >= 5
    for line in lines:
        payload = json.loads(line)
        assert payload["operation_id"] != "none"


@pytest.mark.security
def test_storage_error_safe_contract_does_not_leak_internal_details(tmp_path: Path) -> None:
    # Passing an existing directory as db_path triggers a SQLite open failure.
    bad_db = SQLiteDatabase(tmp_path)
    with pytest.raises(StorageError) as exc_info:
        bad_db.initialize()

    safe = to_safe_error(exc_info.value)
    assert safe.error_code == "STORAGE_CONNECTION_ERROR"
    assert str(tmp_path) not in safe.user_message
    assert str(tmp_path) not in safe.corrective_action
    assert "sqlite" not in safe.user_message.lower()
