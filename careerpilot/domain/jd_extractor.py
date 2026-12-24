"""Deterministic, rule-based job requirement extractor built on Segment 1 skills."""

from __future__ import annotations

import re
from dataclasses import dataclass

from careerpilot.domain.jd_models import (
    CATEGORY_EDUCATION,
    CATEGORY_EXPERIENCE,
    normalize_jd_text,
)
from careerpilot.domain.skill_normalizer import SkillExtractor

_EXPERIENCE_RANGE_RE = re.compile(
    r"(?i)\b(?:at\s+least\s+|minimum\s+(?:of\s+)?)?"
    r"(\d{1,2})\s*(?:-|\u2013|to)\s*(\d{1,2})\s*\+?\s*"
    r"(?:years?|yrs?)(?:'s?)?\s+"
    r"(?:of\s+)?(?:[A-Za-z0-9+#./-]+\s+){0,2}"
    r"(?:experience|exp\.?|background)\b"
)

_EXPERIENCE_SINGLE_RE = re.compile(
    r"(?i)\b(?:at\s+least\s+|minimum\s+(?:of\s+)?)?"
    r"(\d{1,2})\s*(\+)?\s*"
    r"(?:years?|yrs?)(?:'s?)?\s+"
    r"(?:of\s+)?(?:[A-Za-z0-9+#./-]+\s+){0,2}"
    r"(?:experience|exp\.?|background)\b"
)

_EDUCATION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "Bachelor's Degree",
        re.compile(
            r"(?i)\b(?:"
            r"bachelor(?:'s|s)?(?:\s+degree)?"
            r"|b\.?\s?sc\.?"
            r"|b\.?\s?tech\.?"
            r"|b\.?\s?e\.?"
            r"|b\.?\s?s\.?(?=\s+(?:in|degree|or)\b)"
            r")\b"
        ),
    ),
    (
        "Master's Degree",
        re.compile(
            r"(?i)\b(?:"
            r"master(?:'s|s)?(?:\s+degree)?"
            r"|m\.?\s?sc\.?"
            r"|m\.?\s?tech\.?"
            r"|m\.?\s?e\.?"
            r"|mba"
            r"|m\.?\s?s\.?(?=\s+(?:in|degree|or)\b)"
            r")\b"
        ),
    ),
    (
        "PhD / Doctorate",
        re.compile(r"(?i)\b(?:ph\.?\s?d\.?|doctorate(?:\s+degree)?)\b"),
    ),
)


@dataclass(frozen=True, slots=True)
class ExtractedRequirement:
    """Unsaved deterministic requirement candidate extracted from normalized JD text."""

    canonical_skill_or_criterion: str
    source_phrase: str
    category: str


class JDRequirementExtractor:
    """Extracts skills, experience-year ranges, and education criteria from JD text."""

    def __init__(self, skill_extractor: SkillExtractor | None = None) -> None:
        self._skill_extractor = skill_extractor if skill_extractor is not None else SkillExtractor()

    @property
    def dictionary_version(self) -> str:
        """Return the active Segment 1 skill vocabulary version."""
        return self._skill_extractor.dictionary_version

    def extract(self, text: str) -> tuple[ExtractedRequirement, ...]:
        """Extract deduplicated role requirements from raw or normalized JD text."""
        normalized = normalize_jd_text(text)
        results: list[ExtractedRequirement] = []
        seen_keys: set[tuple[str, str]] = set()

        # 1. Canonical skills via Segment 1 controlled vocabulary.
        skill_result = self._skill_extractor.extract(normalized)
        for skill in skill_result.skills:
            source_phrase = (
                skill.source_phrases[0] if skill.source_phrases else skill.canonical_name
            )
            key = (skill.canonical_name.casefold(), skill.category.value)
            if key not in seen_keys:
                seen_keys.add(key)
                results.append(
                    ExtractedRequirement(
                        canonical_skill_or_criterion=skill.canonical_name,
                        source_phrase=source_phrase,
                        category=skill.category.value,
                    )
                )

        # 2. Experience-year requirements (ranges first so "3-5 years" isn't split).
        occupied_exp_spans: list[tuple[int, int]] = []
        for match in _EXPERIENCE_RANGE_RE.finditer(normalized):
            low, high = int(match.group(1)), int(match.group(2))
            if low <= 0 or high < low or high > 40:
                continue
            occupied_exp_spans.append(match.span())
            criterion = f"{low}-{high} years experience"
            key = (criterion.casefold(), CATEGORY_EXPERIENCE)
            if key not in seen_keys:
                seen_keys.add(key)
                results.append(
                    ExtractedRequirement(
                        canonical_skill_or_criterion=criterion,
                        source_phrase=match.group(0).strip(),
                        category=CATEGORY_EXPERIENCE,
                    )
                )

        for match in _EXPERIENCE_SINGLE_RE.finditer(normalized):
            start, end = match.span()
            if any(
                start < occ_end and end > occ_start for occ_start, occ_end in occupied_exp_spans
            ):
                continue
            years = int(match.group(1))
            if years <= 0 or years > 40:
                continue
            raw_phrase = match.group(0).strip()
            is_plus = bool(match.group(2)) or raw_phrase.lower().startswith(("at least", "minimum"))
            suffix = "+" if is_plus else ""
            criterion = f"{years}{suffix} years experience"
            key = (criterion.casefold(), CATEGORY_EXPERIENCE)
            if key not in seen_keys:
                seen_keys.add(key)
                results.append(
                    ExtractedRequirement(
                        canonical_skill_or_criterion=criterion,
                        source_phrase=raw_phrase,
                        category=CATEGORY_EXPERIENCE,
                    )
                )

        # 3. Education criteria (deduplicated per canonical degree level).
        for canonical_degree, pattern in _EDUCATION_PATTERNS:
            edu_match = pattern.search(normalized)
            if edu_match is None:
                continue
            key = (canonical_degree.casefold(), CATEGORY_EDUCATION)
            if key not in seen_keys:
                seen_keys.add(key)
                results.append(
                    ExtractedRequirement(
                        canonical_skill_or_criterion=canonical_degree,
                        source_phrase=edu_match.group(0).strip(),
                        category=CATEGORY_EDUCATION,
                    )
                )

        return tuple(results)
