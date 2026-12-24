"""Unit tests for technical-token-safe skill normalization and extraction."""

from __future__ import annotations

import pytest

from careerpilot.domain import (
    MatchType,
    SkillCategory,
    SkillExtractor,
    normalize_text,
    normalize_token,
)


@pytest.mark.unit
@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("  Python   3 ", "python 3"),
        ("C++,", "c++"),
        ("C#.", "c#"),
        ("(C++)", "c++"),
        (".NET", ".net"),
        (".NET.", ".net"),
        ("...python", "python"),
        ("Node.js!", "node.js"),
        ("SQL\tServer;", "sql server"),
        ("CI/CD", "ci/cd"),
        ("Scikit\u2013learn", "scikit-learn"),
        ("OAuth 2.0,", "oauth 2.0"),
        ("   ", ""),
    ],
)
def test_normalize_token_preserves_technical_characters(raw: str, expected: str) -> None:
    assert normalize_token(raw) == expected


@pytest.mark.unit
def test_normalize_text_cleans_whitespace_and_preserves_case() -> None:
    raw = "Line 1:   Python   3\r\n\r\n\r\nLine 2:\tC++ and  .NET  "
    assert normalize_text(raw) == "Line 1: Python 3\n\nLine 2: C++ and .NET"


@pytest.mark.unit
def test_extracts_empty_and_whitespace_safely() -> None:
    extractor = SkillExtractor()
    for text in ("", "   \n\t  "):
        result = extractor.extract(text)
        assert result.dictionary_version == "1.0.0"
        assert result.skills == ()
        assert result.mentions == ()
        assert result.canonical_names == ()


@pytest.mark.unit
def test_exact_vs_alias_classification_and_version_metadata() -> None:
    extractor = SkillExtractor()
    text = "Built APIs with Python, Py scripts, Postgres, and K8s."
    result = extractor.extract(text)

    assert result.dictionary_version == "1.0.0"
    by_name = {skill.canonical_name: skill for skill in result.skills}

    assert set(by_name) == {"Python", "PostgreSQL", "Kubernetes"}

    python = by_name["Python"]
    assert python.category is SkillCategory.LANGUAGES
    assert python.match_types == (MatchType.EXACT, MatchType.ALIAS)
    assert python.source_phrases == ("Python", "Py")
    assert python.dictionary_version == "1.0.0"
    assert [(m.source_phrase, m.match_type) for m in python.mentions] == [
        ("Python", MatchType.EXACT),
        ("Py", MatchType.ALIAS),
    ]

    postgres = by_name["PostgreSQL"]
    assert postgres.category is SkillCategory.DATA_DATABASES
    assert postgres.match_types == (MatchType.ALIAS,)
    assert postgres.source_phrases == ("Postgres",)

    k8s = by_name["Kubernetes"]
    assert k8s.category is SkillCategory.CLOUD_DEVOPS
    assert k8s.match_types == (MatchType.ALIAS,)
    assert k8s.source_phrases == ("K8s",)


@pytest.mark.unit
def test_special_character_skills_match_without_mangling() -> None:
    extractor = SkillExtractor()
    text = "Stack: C++, C#, .NET, ASP.NET Core, Node.js, SQL Server, CI/CD, and C/C++."
    result = extractor.extract(text)

    expected = {
        "C",
        "C++",
        "C#",
        ".NET",
        "ASP.NET Core",
        "Node.js",
        "SQL Server",
        "CI/CD",
    }
    assert set(result.canonical_names) == expected

    # Verify offsets accurately slice back to the exact source phrases.
    for mention in result.mentions:
        assert text[mention.start : mention.end] == mention.source_phrase


@pytest.mark.unit
def test_longest_match_prevents_partial_overlaps() -> None:
    extractor = SkillExtractor()
    text = (
        "Experience with SQL Server, PostgreSQL, ASP.NET Core, "
        "GitHub Actions, GitLab CI/CD, and Django REST Framework."
    )
    result = extractor.extract(text)
    names = set(result.canonical_names)

    assert "SQL Server" in names
    assert "SQL" not in names
    assert "PostgreSQL" in names
    assert "ASP.NET Core" in names
    assert ".NET" not in names
    assert "GitHub Actions" in names
    assert "GitHub" not in names
    assert "GitLab CI" in names
    assert "GitLab" not in names
    assert "CI/CD" not in names
    assert "Django" in names
    assert "REST APIs" not in names


@pytest.mark.unit
def test_deduplication_preserves_all_source_phrases_and_mentions() -> None:
    extractor = SkillExtractor()
    text = "Used Python 3 for ETL, python for automation, and Py for quick CLI tools."
    result = extractor.extract(text)

    python_skills = [skill for skill in result.skills if skill.canonical_name == "Python"]
    assert len(python_skills) == 1

    python = python_skills[0]
    assert python.source_phrases == ("Python 3", "python", "Py")
    assert len(python.mentions) == 3
    assert [m.match_type for m in python.mentions] == [
        MatchType.ALIAS,
        MatchType.EXACT,
        MatchType.ALIAS,
    ]
    assert python.match_types == (MatchType.EXACT, MatchType.ALIAS)


@pytest.mark.unit
def test_false_positive_guards_for_substrings_urls_and_prose() -> None:
    extractor = SkillExtractor()
    text = (
        "We want to go fast with R&D, Objective-C, C-level leadership, "
        "the rest of the team, express our vision, spark ideas, "
        "and visit https://python.org using JavaScript."
    )
    result = extractor.extract(text)
    names = set(result.canonical_names)

    assert names == {"JavaScript"}
    assert "Java" not in names
    assert "Go" not in names
    assert "R" not in names
    assert "C" not in names
    assert "REST APIs" not in names
    assert "Express.js" not in names
    assert "Apache Spark" not in names
    assert "Python" not in names


@pytest.mark.unit
def test_case_sensitive_languages_match_when_capitalized() -> None:
    extractor = SkillExtractor()
    text = "Languages: C, R, Go, golang, and Rust."
    result = extractor.extract(text)
    names = set(result.canonical_names)

    assert names == {"C", "R", "Go", "Rust"}
    go_skill = next(skill for skill in result.skills if skill.canonical_name == "Go")
    assert go_skill.source_phrases == ("Go", "golang")
    assert go_skill.match_types == (MatchType.EXACT, MatchType.ALIAS)


@pytest.mark.unit
def test_extraction_is_deterministic_across_repeated_runs() -> None:
    extractor = SkillExtractor()
    text = "Python 3, SQL Server, PostgreSQL, Docker, Kubernetes (K8s), AWS, C++, C#, Node.js."
    first = extractor.extract(text)
    second = extractor.extract(text)
    assert first == second


@pytest.mark.unit
def test_handles_multiline_and_unicode_dash_terms() -> None:
    extractor = SkillExtractor()
    text = "Worked on SQL\nServer, Microsoft  SQL   Server, and Scikit\u2013learn pipelines."
    result = extractor.extract(text)
    names = set(result.canonical_names)

    assert "SQL Server" in names
    assert "Scikit-learn" in names
    sql_server = next(s for s in result.skills if s.canonical_name == "SQL Server")
    assert len(sql_server.mentions) == 2
