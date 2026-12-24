"""Deterministic, technical-token-safe skill normalization and extraction engine."""

from __future__ import annotations

import re
from dataclasses import dataclass

from careerpilot.domain.skill_vocab import (
    MatchType,
    SkillCategory,
    SkillEntry,
    SkillVocabulary,
    load_default_vocabulary,
    normalize_token,
)

_UNICODE_DASH_CLASS = r"[\-\u2010-\u2015\u2212]"
_MULTI_WHITESPACE_RE = re.compile(r"[ \t\f\v]+")
_NEWLINES_RE = re.compile(r"\r\n?|\n")
_MULTI_BLANK_LINES_RE = re.compile(r"\n{3,}")

__all__ = [
    "ExtractedSkill",
    "SkillExtractionResult",
    "SkillExtractor",
    "SkillMention",
    "normalize_text",
    "normalize_token",
]


def normalize_text(text: str) -> str:
    """Normalize line endings and repeated whitespace while preserving case and punctuation."""
    normalized = _NEWLINES_RE.sub("\n", text)
    lines = [_MULTI_WHITESPACE_RE.sub(" ", line).strip() for line in normalized.split("\n")]
    joined = "\n".join(lines)
    return _MULTI_BLANK_LINES_RE.sub("\n\n", joined).strip()


@dataclass(frozen=True, slots=True)
class SkillMention:
    """Single matched occurrence of a skill in source text with exact provenance."""

    canonical_name: str
    category: SkillCategory
    source_phrase: str
    match_type: MatchType
    start: int
    end: int
    dictionary_version: str


@dataclass(frozen=True, slots=True)
class ExtractedSkill:
    """Deduplicated canonical skill retaining all matched source phrases and mentions."""

    canonical_name: str
    category: SkillCategory
    match_types: tuple[MatchType, ...]
    source_phrases: tuple[str, ...]
    mentions: tuple[SkillMention, ...]
    dictionary_version: str


@dataclass(frozen=True, slots=True)
class SkillExtractionResult:
    """Complete deterministic output of extracting skills from a piece of text."""

    dictionary_version: str
    skills: tuple[ExtractedSkill, ...]
    mentions: tuple[SkillMention, ...]

    @property
    def canonical_names(self) -> tuple[str, ...]:
        """Return deduplicated canonical skill names in order of first appearance."""
        return tuple(skill.canonical_name for skill in self.skills)


@dataclass(frozen=True, slots=True)
class _CompiledTerm:
    entry: SkillEntry
    match_type: MatchType
    pattern: re.Pattern[str]
    term_length: int


def _build_term_pattern(term: str, *, case_sensitive: bool) -> re.Pattern[str]:
    cleaned = term.strip()
    parts = cleaned.split()
    escaped_parts = [re.escape(part).replace(r"\-", _UNICODE_DASH_CLASS) for part in parts]
    body = r"\s+".join(escaped_parts)

    # Boundary rules preserve technical tokens (C++, C#, .NET, Node.js, CI/CD) while preventing
    # substring false positives (Java in JavaScript, SQL in PostgreSQL, Python in python.org).
    left_boundary = r"(?<![A-Za-z0-9_+#-])"
    if len(cleaned) == 1:
        right_boundary = r"(?![A-Za-z0-9_+#&-])"
    else:
        right_boundary = r"(?![A-Za-z0-9_+#]|\.[A-Za-z0-9_])"

    flags = 0 if case_sensitive else re.IGNORECASE
    return re.compile(f"{left_boundary}{body}{right_boundary}", flags)


class SkillExtractor:
    """Pure-Python deterministic extractor mapping raw text to canonical skills."""

    def __init__(self, vocabulary: SkillVocabulary | None = None) -> None:
        self._vocabulary = vocabulary if vocabulary is not None else load_default_vocabulary()
        self._compiled_terms = self._compile_vocabulary(self._vocabulary)

    @property
    def vocabulary(self) -> SkillVocabulary:
        """Return the active versioned SkillVocabulary."""
        return self._vocabulary

    @property
    def dictionary_version(self) -> str:
        """Return the semantic version of the active vocabulary."""
        return self._vocabulary.dictionary_version

    @staticmethod
    def _compile_vocabulary(vocabulary: SkillVocabulary) -> tuple[_CompiledTerm, ...]:
        compiled: list[_CompiledTerm] = []
        for entry in vocabulary.entries:
            cs_normalized = {normalize_token(term) for term in entry.case_sensitive_terms}
            norm_canonical = entry.normalized_canonical

            for term in entry.all_terms:
                norm_term = normalize_token(term)
                match_type = MatchType.EXACT if norm_term == norm_canonical else MatchType.ALIAS
                is_case_sensitive = norm_term in cs_normalized
                compiled.append(
                    _CompiledTerm(
                        entry=entry,
                        match_type=match_type,
                        pattern=_build_term_pattern(term, case_sensitive=is_case_sensitive),
                        term_length=len(norm_term),
                    )
                )

        # Deterministic compilation order: longer terms first, exact before alias.
        compiled.sort(
            key=lambda item: (
                -item.term_length,
                0 if item.match_type is MatchType.EXACT else 1,
                item.entry.canonical_name,
            )
        )
        return tuple(compiled)

    def extract(self, text: str) -> SkillExtractionResult:
        """Extract deduplicated canonical skills and full provenance from raw text."""
        if not text or not text.strip():
            return SkillExtractionResult(
                dictionary_version=self.dictionary_version,
                skills=(),
                mentions=(),
            )

        candidates: list[SkillMention] = []
        for compiled in self._compiled_terms:
            for match in compiled.pattern.finditer(text):
                start, end = match.span()
                candidates.append(
                    SkillMention(
                        canonical_name=compiled.entry.canonical_name,
                        category=compiled.entry.category,
                        source_phrase=match.group(0),
                        match_type=compiled.match_type,
                        start=start,
                        end=end,
                        dictionary_version=self.dictionary_version,
                    )
                )

        # Longest non-overlapping span wins; exact beats alias on equal span length.
        candidates.sort(
            key=lambda m: (
                -(m.end - m.start),
                0 if m.match_type is MatchType.EXACT else 1,
                m.start,
                m.canonical_name,
            )
        )

        selected: list[SkillMention] = []
        occupied_spans: list[tuple[int, int]] = []
        for mention in candidates:
            if any(mention.start < end and mention.end > start for start, end in occupied_spans):
                continue
            selected.append(mention)
            occupied_spans.append((mention.start, mention.end))

        selected.sort(key=lambda m: (m.start, m.end, m.canonical_name))

        grouped_mentions: dict[str, list[SkillMention]] = {}
        for mention in selected:
            grouped_mentions.setdefault(mention.canonical_name, []).append(mention)

        extracted_skills: list[ExtractedSkill] = []
        for canonical_name, mentions in grouped_mentions.items():
            seen_phrases: list[str] = []
            has_exact = False
            has_alias = False
            for mention in mentions:
                if mention.source_phrase not in seen_phrases:
                    seen_phrases.append(mention.source_phrase)
                if mention.match_type is MatchType.EXACT:
                    has_exact = True
                else:
                    has_alias = True

            match_types: list[MatchType] = []
            if has_exact:
                match_types.append(MatchType.EXACT)
            if has_alias:
                match_types.append(MatchType.ALIAS)

            extracted_skills.append(
                ExtractedSkill(
                    canonical_name=canonical_name,
                    category=mentions[0].category,
                    match_types=tuple(match_types),
                    source_phrases=tuple(seen_phrases),
                    mentions=tuple(mentions),
                    dictionary_version=self.dictionary_version,
                )
            )

        return SkillExtractionResult(
            dictionary_version=self.dictionary_version,
            skills=tuple(extracted_skills),
            mentions=tuple(selected),
        )
