"""Unit tests for versioned skill vocabulary loading and schema validation."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from careerpilot.domain import (
    MatchType,
    SkillCategory,
    SkillEntry,
    SkillVocabulary,
    load_default_vocabulary,
    load_vocabulary_from_dict,
    load_vocabulary_from_json,
    normalize_token,
    validate_vocabulary,
)
from careerpilot.foundation.exceptions import ValidationError


@pytest.mark.unit
def test_default_vocabulary_loads_and_covers_all_categories() -> None:
    vocab = load_default_vocabulary()

    assert vocab.dictionary_version == "1.0.0"
    assert "Software Engineering" in vocab.domain
    assert len(vocab.entries) >= 80

    present_categories = {entry.category for entry in vocab.entries}
    assert present_categories == set(SkillCategory)

    # Validation must pass cleanly with zero duplicate or ambiguous aliases.
    validate_vocabulary(vocab)


@pytest.mark.unit
def test_default_vocabulary_contains_prd_example_mappings() -> None:
    vocab = load_default_vocabulary()

    py_exact = vocab.lookup_term("Python")
    assert py_exact is not None
    assert py_exact[0].canonical_name == "Python"
    assert py_exact[1] is MatchType.EXACT

    for alias, expected_canonical in [
        ("Py", "Python"),
        ("Python 3", "Python"),
        ("Postgres", "PostgreSQL"),
        ("K8s", "Kubernetes"),
        ("MSSQL", "SQL Server"),
    ]:
        found = vocab.lookup_term(alias)
        assert found is not None, f"Missing expected alias {alias!r}"
        assert found[0].canonical_name == expected_canonical
        assert found[1] is MatchType.ALIAS

    assert vocab.lookup_term("NonExistentTechXYZ") is None
    assert vocab.lookup_term("   ") is None


@pytest.mark.unit
def test_default_vocabulary_has_no_ambiguous_aliases() -> None:
    vocab = load_default_vocabulary()
    seen: dict[str, str] = {}

    for entry in vocab.entries:
        for term in entry.all_terms:
            normalized = normalize_token(term)
            assert normalized, f"Empty normalized term in {entry.canonical_name!r}"
            assert normalized not in seen, (
                f"Term {term!r} (normalized={normalized!r}) maps to both "
                f"{seen[normalized]!r} and {entry.canonical_name!r}"
            )
            seen[normalized] = entry.canonical_name


@pytest.mark.unit
@pytest.mark.parametrize(
    "bad_version",
    ["", "1.0", "v1.0.0", "1.0.a", "1.2.3.4"],
)
def test_rejects_invalid_dictionary_version(bad_version: str) -> None:
    vocab = SkillVocabulary(
        dictionary_version=bad_version,
        domain="SWE",
        entries=(SkillEntry("Python", SkillCategory.LANGUAGES, ("Py",)),),
    )
    with pytest.raises(ValidationError) as exc_info:
        validate_vocabulary(vocab)
    assert exc_info.value.error_code == "INVALID_VOCABULARY"


@pytest.mark.unit
def test_rejects_empty_domain_or_entries() -> None:
    empty_domain = SkillVocabulary(
        dictionary_version="1.0.0",
        domain="   ",
        entries=(SkillEntry("Python", SkillCategory.LANGUAGES),),
    )
    with pytest.raises(ValidationError):
        validate_vocabulary(empty_domain)

    empty_entries = SkillVocabulary(
        dictionary_version="1.0.0",
        domain="SWE",
        entries=(),
    )
    with pytest.raises(ValidationError):
        validate_vocabulary(empty_entries)


@pytest.mark.unit
def test_rejects_conflicting_alias_across_entries() -> None:
    data: dict[str, Any] = {
        "dictionary_version": "1.0.0",
        "domain": "Test",
        "skills": [
            {"canonical_name": "Python", "category": "Languages", "aliases": ["Py"]},
            {"canonical_name": "PyTorch", "category": "Frameworks", "aliases": ["py"]},
        ],
    }
    with pytest.raises(ValidationError) as exc_info:
        load_vocabulary_from_dict(data)
    assert exc_info.value.error_code == "VOCABULARY_COLLISION"


@pytest.mark.unit
def test_rejects_alias_colliding_with_other_canonical_name() -> None:
    data: dict[str, Any] = {
        "dictionary_version": "1.0.0",
        "domain": "Test",
        "skills": [
            {"canonical_name": "Java", "category": "Languages", "aliases": []},
            {"canonical_name": "JavaScript", "category": "Languages", "aliases": ["java"]},
        ],
    }
    with pytest.raises(ValidationError) as exc_info:
        load_vocabulary_from_dict(data)
    assert exc_info.value.error_code == "VOCABULARY_COLLISION"


@pytest.mark.unit
def test_rejects_duplicate_canonical_self_alias_and_duplicate_alias() -> None:
    dup_canonical = {
        "dictionary_version": "1.0.0",
        "skills": [
            {"canonical_name": "Docker", "category": "Cloud/DevOps"},
            {"canonical_name": "docker", "category": "Cloud/DevOps"},
        ],
    }
    with pytest.raises(ValidationError) as exc_info:
        load_vocabulary_from_dict(dup_canonical)
    assert exc_info.value.error_code == "VOCABULARY_COLLISION"

    self_alias = {
        "dictionary_version": "1.0.0",
        "skills": [
            {"canonical_name": "Python", "category": "Languages", "aliases": ["python"]},
        ],
    }
    with pytest.raises(ValidationError) as exc_info:
        load_vocabulary_from_dict(self_alias)
    assert exc_info.value.error_code == "INVALID_VOCABULARY"

    dup_alias = {
        "dictionary_version": "1.0.0",
        "skills": [
            {"canonical_name": "Kubernetes", "category": "Cloud/DevOps", "aliases": ["K8s", "k8s"]},
        ],
    }
    with pytest.raises(ValidationError) as exc_info:
        load_vocabulary_from_dict(dup_alias)
    assert exc_info.value.error_code == "VOCABULARY_COLLISION"


@pytest.mark.unit
def test_rejects_invalid_category_blank_fields_and_bad_case_sensitive_term() -> None:
    bad_cat = {
        "dictionary_version": "1.0.0",
        "skills": [{"canonical_name": "Python", "category": "Soft Skills"}],
    }
    with pytest.raises(ValidationError):
        load_vocabulary_from_dict(bad_cat)

    blank_alias = {
        "dictionary_version": "1.0.0",
        "skills": [{"canonical_name": "Python", "category": "Languages", "aliases": ["  "]}],
    }
    with pytest.raises(ValidationError):
        load_vocabulary_from_dict(blank_alias)

    bad_cs = {
        "dictionary_version": "1.0.0",
        "skills": [
            {
                "canonical_name": "Go",
                "category": "Languages",
                "aliases": ["Golang"],
                "case_sensitive_terms": ["Python"],
            }
        ],
    }
    with pytest.raises(ValidationError):
        load_vocabulary_from_dict(bad_cs)


@pytest.mark.unit
def test_rejects_malformed_dict_and_json_file(tmp_path: Path) -> None:
    with pytest.raises(ValidationError):
        load_vocabulary_from_dict({"dictionary_version": "1.0.0"})

    with pytest.raises(ValidationError):
        load_vocabulary_from_dict({"dictionary_version": "1.0.0", "skills": "not-a-list"})

    with pytest.raises(ValidationError):
        load_vocabulary_from_dict({"dictionary_version": "1.0.0", "skills": [{}]})

    bad_json = tmp_path / "broken.json"
    bad_json.write_text("{invalid json", encoding="utf-8")
    with pytest.raises(ValidationError):
        load_vocabulary_from_json(bad_json)

    missing_json = tmp_path / "does_not_exist.json"
    with pytest.raises(ValidationError):
        load_vocabulary_from_json(missing_json)

    list_json = tmp_path / "array.json"
    list_json.write_text(json.dumps([]), encoding="utf-8")
    with pytest.raises(ValidationError):
        load_vocabulary_from_json(list_json)

    valid_json = tmp_path / "valid.json"
    valid_json.write_text(
        json.dumps(
            {
                "dictionary_version": "2.1.0",
                "domain": "Custom",
                "skills": [
                    {
                        "canonical_name": "Python",
                        "category": "Languages",
                        "aliases": ["Py"],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    loaded = load_vocabulary_from_json(valid_json)
    assert loaded.dictionary_version == "2.1.0"
    assert loaded.domain == "Custom"
    assert len(loaded.entries) == 1
