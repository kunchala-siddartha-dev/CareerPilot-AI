"""Versioned, validated controlled skill vocabulary models and loader."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from enum import StrEnum
from importlib.resources import files
from pathlib import Path
from typing import Any

from careerpilot.foundation.exceptions import ValidationError

DEFAULT_VOCABULARY_RESOURCE = "skills_v1.json"
DEFAULT_VOCABULARY_PACKAGE = "careerpilot.domain.data"

_SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+$")
_WHITESPACE_RE = re.compile(r"\s+")
_UNICODE_DASHES_RE = re.compile(r"[\u2010-\u2015\u2212]")
_LEADING_STRIP_CHARS = ",;:\"'()[]{}<>!?~`*"
_TRAILING_STRIP_CHARS = ".,;:\"'()[]{}<>!?~`*"


class SkillCategory(StrEnum):
    """Canonical MVP skill categories for Software Engineering, Data, and Cloud/IT."""

    LANGUAGES = "Languages"
    DATA_DATABASES = "Data/Databases"
    CLOUD_DEVOPS = "Cloud/DevOps"
    FRAMEWORKS = "Frameworks"
    CORE_ENGINEERING = "Core Engineering"


class MatchType(StrEnum):
    """Indicates whether a skill mention matched the canonical name or an alias."""

    EXACT = "exact"
    ALIAS = "alias"


def normalize_token(text: str) -> str:
    """Normalize case, whitespace, dashes, and outer punctuation without mangling tech tokens.

    Preserves meaningful internal/suffix technical characters such as '+', '#', '.', '-', and '/'.
    """
    cleaned = _UNICODE_DASHES_RE.sub("-", text)
    cleaned = _WHITESPACE_RE.sub(" ", cleaned).strip()
    cleaned = cleaned.strip(_LEADING_STRIP_CHARS).rstrip(_TRAILING_STRIP_CHARS)
    # Strip repeated leading dots (e.g. "...python") while preserving single-dot prefixes (".net").
    if cleaned.startswith(".."):
        cleaned = cleaned.lstrip(".")
    while cleaned.startswith(".") and (len(cleaned) == 1 or not cleaned[1].isalnum()):
        cleaned = cleaned[1:]
    cleaned = cleaned.strip(_LEADING_STRIP_CHARS).rstrip(_TRAILING_STRIP_CHARS)
    return cleaned.casefold()


@dataclass(frozen=True, slots=True)
class SkillEntry:
    """Single canonical skill definition within a versioned vocabulary."""

    canonical_name: str
    category: SkillCategory
    aliases: tuple[str, ...] = ()
    case_sensitive_terms: tuple[str, ...] = ()

    @property
    def normalized_canonical(self) -> str:
        """Return normalized form of the canonical name."""
        return normalize_token(self.canonical_name)

    @property
    def all_terms(self) -> tuple[str, ...]:
        """Return canonical name followed by all declared aliases."""
        return (self.canonical_name, *self.aliases)


@dataclass(frozen=True, slots=True)
class SkillVocabulary:
    """Immutable, versioned controlled vocabulary mapping normalized terms to canonical skills."""

    dictionary_version: str
    domain: str
    entries: tuple[SkillEntry, ...]

    def lookup_term(self, term: str) -> tuple[SkillEntry, MatchType] | None:
        """Look up a single raw term (canonical or alias) and return entry + match type."""
        normalized = normalize_token(term)
        if not normalized:
            return None
        for entry in self.entries:
            if normalized == entry.normalized_canonical:
                return entry, MatchType.EXACT
            if any(normalized == normalize_token(alias) for alias in entry.aliases):
                return entry, MatchType.ALIAS
        return None


def validate_vocabulary(vocabulary: SkillVocabulary) -> None:
    """Validate schema invariants and ensure zero ambiguous or colliding terms.

    Raises:
        ValidationError: If version, categories, names, aliases, or case-sensitive rules
            violate vocabulary integrity constraints.
    """
    if not _SEMVER_RE.match(vocabulary.dictionary_version.strip()):
        raise ValidationError(
            f"Invalid dictionary_version: {vocabulary.dictionary_version!r}. "
            "Expected MAJOR.MINOR.PATCH.",
            error_code="INVALID_VOCABULARY",
            user_message="The skill vocabulary version format is invalid.",
            corrective_action="Use semantic versioning in MAJOR.MINOR.PATCH format (e.g., 1.0.0).",
        )

    if not vocabulary.domain.strip():
        raise ValidationError(
            "Vocabulary domain must not be empty.",
            error_code="INVALID_VOCABULARY",
            user_message="The skill vocabulary domain metadata is missing.",
            corrective_action="Provide a non-empty domain description in the vocabulary file.",
        )

    if not vocabulary.entries:
        raise ValidationError(
            "Vocabulary must contain at least one skill entry.",
            error_code="INVALID_VOCABULARY",
            user_message="The skill vocabulary contains no skills.",
            corrective_action="Add at least one valid skill entry to the vocabulary.",
        )

    seen_terms: dict[str, tuple[str, str]] = {}
    allowed_categories = set(SkillCategory)

    for entry in vocabulary.entries:
        if entry.category not in allowed_categories:
            raise ValidationError(
                f"Invalid category {entry.category!r} for skill {entry.canonical_name!r}.",
                error_code="INVALID_VOCABULARY",
                user_message="A skill entry uses an unsupported category.",
                corrective_action="Use one of the approved MVP skill categories.",
            )

        norm_canonical = entry.normalized_canonical
        if not norm_canonical:
            raise ValidationError(
                f"Skill canonical_name is blank: {entry.canonical_name!r}.",
                error_code="INVALID_VOCABULARY",
                user_message="A skill entry is missing its canonical name.",
                corrective_action="Provide a non-empty canonical_name for every skill entry.",
            )

        if norm_canonical in seen_terms:
            existing_canonical, existing_kind = seen_terms[norm_canonical]
            raise ValidationError(
                f"Duplicate/colliding canonical name {entry.canonical_name!r} "
                f"(normalized={norm_canonical!r}) conflicts with {existing_kind} "
                f"of {existing_canonical!r}.",
                error_code="VOCABULARY_COLLISION",
                user_message="The skill vocabulary contains conflicting skill definitions.",
                corrective_action=(
                    "Ensure every canonical skill name and alias maps uniquely to one skill."
                ),
            )
        seen_terms[norm_canonical] = (entry.canonical_name, "canonical_name")

        entry_norm_terms: set[str] = {norm_canonical}
        for alias in entry.aliases:
            norm_alias = normalize_token(alias)
            if not norm_alias:
                raise ValidationError(
                    f"Blank alias declared for skill {entry.canonical_name!r}: {alias!r}.",
                    error_code="INVALID_VOCABULARY",
                    user_message="A skill entry contains an empty alias.",
                    corrective_action="Remove blank aliases from the skill vocabulary.",
                )
            if norm_alias == norm_canonical:
                raise ValidationError(
                    f"Self-alias {alias!r} duplicates canonical_name {entry.canonical_name!r}.",
                    error_code="INVALID_VOCABULARY",
                    user_message="A skill entry repeats its own canonical name as an alias.",
                    corrective_action="Remove self-referencing aliases from the skill vocabulary.",
                )
            if norm_alias in entry_norm_terms:
                raise ValidationError(
                    f"Duplicate alias {alias!r} within skill {entry.canonical_name!r}.",
                    error_code="VOCABULARY_COLLISION",
                    user_message="A skill entry lists the same alias more than once.",
                    corrective_action="Deduplicate aliases within each skill entry.",
                )
            if norm_alias in seen_terms:
                existing_canonical, existing_kind = seen_terms[norm_alias]
                raise ValidationError(
                    f"Ambiguous alias {alias!r} for {entry.canonical_name!r} "
                    f"(normalized={norm_alias!r}) conflicts with {existing_kind} "
                    f"of {existing_canonical!r}.",
                    error_code="VOCABULARY_COLLISION",
                    user_message="The skill vocabulary contains an ambiguous alias mapping.",
                    corrective_action="Assign each alias to exactly one canonical skill.",
                )
            seen_terms[norm_alias] = (entry.canonical_name, "alias")
            entry_norm_terms.add(norm_alias)

        for cs_term in entry.case_sensitive_terms:
            norm_cs = normalize_token(cs_term)
            if not norm_cs or norm_cs not in entry_norm_terms:
                raise ValidationError(
                    f"case_sensitive_term {cs_term!r} is not declared as canonical_name or "
                    f"alias of {entry.canonical_name!r}.",
                    error_code="INVALID_VOCABULARY",
                    user_message="A case-sensitive matching rule references an unknown term.",
                    corrective_action=(
                        "Only list terms from the same skill entry's canonical name or aliases."
                    ),
                )


def _require_str(raw: Any, field_name: str) -> str:
    if not isinstance(raw, str):
        raise ValidationError(
            f"Expected string for {field_name}, got {type(raw).__name__}.",
            error_code="INVALID_VOCABULARY",
            user_message="The skill vocabulary format is invalid.",
            corrective_action="Check that vocabulary text fields are valid strings.",
        )
    return raw


def _require_str_tuple(
    raw: Any, field_name: str, *, allow_missing: bool = False
) -> tuple[str, ...]:
    if raw is None and allow_missing:
        return ()
    if not isinstance(raw, list) or not all(isinstance(item, str) for item in raw):
        raise ValidationError(
            f"Expected list of strings for {field_name}.",
            error_code="INVALID_VOCABULARY",
            user_message="The skill vocabulary format is invalid.",
            corrective_action=f"Ensure '{field_name}' is a JSON array of strings.",
        )
    return tuple(raw)


def load_vocabulary_from_dict(data: dict[str, Any]) -> SkillVocabulary:
    """Build and validate a SkillVocabulary from a parsed dictionary."""
    if not isinstance(data, dict):
        raise ValidationError(
            f"Vocabulary payload must be a mapping, got {type(data).__name__}.",
            error_code="INVALID_VOCABULARY",
            user_message="The skill vocabulary format is invalid.",
            corrective_action="Provide a valid JSON object representing the skill vocabulary.",
        )

    if "dictionary_version" not in data or "skills" not in data:
        raise ValidationError(
            "Vocabulary missing required top-level keys ('dictionary_version', 'skills').",
            error_code="INVALID_VOCABULARY",
            user_message="The skill vocabulary is missing required fields.",
            corrective_action="Include both 'dictionary_version' and 'skills' in the vocabulary.",
        )

    version = _require_str(data["dictionary_version"], "dictionary_version")
    domain = _require_str(
        data.get("domain", "Software Engineering, Data, and Cloud/IT"),
        "domain",
    )
    raw_skills = data["skills"]
    if not isinstance(raw_skills, list):
        raise ValidationError(
            f"Expected list for 'skills', got {type(raw_skills).__name__}.",
            error_code="INVALID_VOCABULARY",
            user_message="The skill vocabulary format is invalid.",
            corrective_action="Ensure 'skills' is a JSON array of skill entry objects.",
        )

    entries: list[SkillEntry] = []
    for index, raw_entry in enumerate(raw_skills):
        if not isinstance(raw_entry, dict):
            raise ValidationError(
                f"Skill entry at index {index} must be an object.",
                error_code="INVALID_VOCABULARY",
                user_message="The skill vocabulary contains a malformed skill entry.",
                corrective_action="Ensure every item in 'skills' is a valid JSON object.",
            )
        if "canonical_name" not in raw_entry or "category" not in raw_entry:
            raise ValidationError(
                f"Skill entry at index {index} missing 'canonical_name' or 'category'.",
                error_code="INVALID_VOCABULARY",
                user_message="A skill entry is missing required fields.",
                corrective_action="Include 'canonical_name' and 'category' on every skill entry.",
            )

        canonical_name = _require_str(
            raw_entry["canonical_name"], f"skills[{index}].canonical_name"
        )
        raw_category = _require_str(raw_entry["category"], f"skills[{index}].category")
        try:
            category = SkillCategory(raw_category)
        except ValueError as exc:
            raise ValidationError(
                f"Unsupported category {raw_category!r} for skill {canonical_name!r}.",
                error_code="INVALID_VOCABULARY",
                user_message="A skill entry uses an unsupported category.",
                corrective_action=(
                    "Use one of: " + ", ".join(cat.value for cat in SkillCategory) + "."
                ),
                cause=exc,
            ) from exc

        aliases = _require_str_tuple(
            raw_entry.get("aliases"),
            f"skills[{index}].aliases",
            allow_missing=True,
        )
        case_sensitive_terms = _require_str_tuple(
            raw_entry.get("case_sensitive_terms"),
            f"skills[{index}].case_sensitive_terms",
            allow_missing=True,
        )
        entries.append(
            SkillEntry(
                canonical_name=canonical_name,
                category=category,
                aliases=aliases,
                case_sensitive_terms=case_sensitive_terms,
            )
        )

    vocabulary = SkillVocabulary(
        dictionary_version=version.strip(),
        domain=domain.strip(),
        entries=tuple(entries),
    )
    validate_vocabulary(vocabulary)
    return vocabulary


def load_vocabulary_from_json(path: Path) -> SkillVocabulary:
    """Load and validate a SkillVocabulary from a JSON file path."""
    try:
        raw_text = path.read_text(encoding="utf-8")
        data = json.loads(raw_text)
    except (OSError, json.JSONDecodeError) as exc:
        raise ValidationError(
            f"Failed to load skill vocabulary from {path}: {exc}",
            error_code="INVALID_VOCABULARY",
            user_message="The skill vocabulary file could not be read or parsed.",
            corrective_action="Verify the vocabulary file exists and contains valid UTF-8 JSON.",
            cause=exc,
        ) from exc

    if not isinstance(data, dict):
        raise ValidationError(
            f"Vocabulary JSON root in {path} must be an object.",
            error_code="INVALID_VOCABULARY",
            user_message="The skill vocabulary file format is invalid.",
            corrective_action="Ensure the root JSON value in the vocabulary file is an object.",
        )
    return load_vocabulary_from_dict(data)


def load_default_vocabulary() -> SkillVocabulary:
    """Load and validate the bundled v1.0.0 SWE/Data/Cloud skill vocabulary."""
    resource = files(DEFAULT_VOCABULARY_PACKAGE).joinpath(DEFAULT_VOCABULARY_RESOURCE)
    try:
        raw_text = resource.read_text(encoding="utf-8")
        data = json.loads(raw_text)
    except (OSError, json.JSONDecodeError) as exc:
        raise ValidationError(
            f"Failed to load bundled default vocabulary resource: {exc}",
            error_code="INVALID_VOCABULARY",
            user_message="The built-in skill vocabulary could not be loaded.",
            corrective_action="Reinstall the application package to restore bundled resources.",
            cause=exc,
        ) from exc

    if not isinstance(data, dict):
        raise ValidationError(
            "Bundled default vocabulary JSON root must be an object.",
            error_code="INVALID_VOCABULARY",
            user_message="The built-in skill vocabulary format is invalid.",
            corrective_action="Reinstall the application package to restore bundled resources.",
        )
    return load_vocabulary_from_dict(data)
