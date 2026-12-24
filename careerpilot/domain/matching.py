"""Pure-Python deterministic resume-to-job matching engine."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from enum import StrEnum

from careerpilot.domain.jd_models import JobDescriptionWithRequirements, JobRequirement
from careerpilot.domain.profile_models import FullCandidateProfile
from careerpilot.domain.resume_models import ResumeDocument
from careerpilot.domain.skill_normalizer import SkillExtractor


class MatchStatus(StrEnum):
    """Evidence match status for a single usable required job skill."""

    MATCHED = "matched"
    PARTIAL = "partial"
    MISSING = "missing"


class CoverageStatus(StrEnum):
    """Indicates whether a skill coverage percentage could be calculated."""

    CALCULATED = "calculated"
    NOT_CALCULABLE = "not_calculable"


@dataclass(frozen=True, slots=True)
class EvidenceItem:
    """Single documented candidate evidence item linked to its exact source record."""

    canonical_skill: str
    category: str
    source_type: str
    evidence_ref: str
    source_phrase: str


@dataclass(frozen=True, slots=True)
class MatchResult:
    """Deterministic match evaluation for one active skill requirement."""

    match_id: str
    job_id: str
    resume_id: str
    requirement_id: str
    canonical_skill_or_criterion: str
    category: str
    status: MatchStatus
    evidence_refs: tuple[str, ...]
    evidence_ref: str | None
    source_phrases: tuple[str, ...]
    explanation: str
    vocab_version: str


@dataclass(frozen=True, slots=True)
class MatchReport:
    """Complete deterministic resume-to-job comparison report."""

    job_id: str
    resume_id: str
    vocab_version: str
    coverage_status: CoverageStatus
    skill_coverage_pct: float | None
    matched_count: int
    partial_count: int
    missing_count: int
    total_usable_required_skills: int
    results: tuple[MatchResult, ...]
    non_skill_requirements: tuple[JobRequirement, ...]
    methodology_note: str

    @property
    def matched_items(self) -> tuple[MatchResult, ...]:
        """Return all directly matched skill results."""
        return tuple(item for item in self.results if item.status is MatchStatus.MATCHED)

    @property
    def partial_items(self) -> tuple[MatchResult, ...]:
        """Return all partially matched (profile-only) skill results."""
        return tuple(item for item in self.results if item.status is MatchStatus.PARTIAL)

    @property
    def missing_items(self) -> tuple[MatchResult, ...]:
        """Return all skill results with no documented evidence."""
        return tuple(item for item in self.results if item.status is MatchStatus.MISSING)

    @property
    def unmatched_items(self) -> tuple[MatchResult, ...]:
        """Return all non-matched skill results (partial + missing)."""
        return tuple(item for item in self.results if item.status is not MatchStatus.MATCHED)


def _deterministic_match_id(
    job_id: str,
    resume_id: str,
    requirement_id: str,
    vocab_version: str,
) -> str:
    payload = f"{job_id}|{resume_id}|{requirement_id}|{vocab_version}".encode()
    return hashlib.sha256(payload).hexdigest()[:16]


class MatchingEngine:
    """Compares documented candidate evidence against reviewed job requirements."""

    def __init__(self, skill_extractor: SkillExtractor | None = None) -> None:
        self._skill_extractor = skill_extractor if skill_extractor is not None else SkillExtractor()

    @property
    def vocab_version(self) -> str:
        """Return active controlled skill vocabulary version."""
        return self._skill_extractor.dictionary_version

    def aggregate_evidence(
        self,
        full_profile: FullCandidateProfile,
        resume: ResumeDocument,
    ) -> dict[str, tuple[EvidenceItem, ...]]:
        """Collect normalized canonical skills and exact source refs from profile + resume."""
        collected: dict[str, list[EvidenceItem]] = {}
        seen_keys: set[tuple[str, str]] = set()

        def record_item(item: EvidenceItem) -> None:
            key = (item.canonical_skill, item.evidence_ref)
            if key in seen_keys:
                return
            seen_keys.add(key)
            collected.setdefault(item.canonical_skill, []).append(item)

        # 1. Extracted resume text evidence.
        resume_ref = f"resume:{resume.resume_id}"
        resume_skills = self._skill_extractor.extract(resume.extracted_text)
        for extracted in resume_skills.skills:
            phrase = (
                extracted.source_phrases[0]
                if extracted.source_phrases
                else extracted.canonical_name
            )
            record_item(
                EvidenceItem(
                    canonical_skill=extracted.canonical_name,
                    category=extracted.category.value,
                    source_type="resume",
                    evidence_ref=resume_ref,
                    source_phrase=phrase,
                )
            )

        vocab = self._skill_extractor.vocabulary

        # 2. Structured profile skills.
        for skill in full_profile.skills:
            ref = f"profile_skill:{skill.skill_id}"
            lookup = vocab.lookup_term(skill.canonical_skill)
            if lookup is not None:
                entry, _ = lookup
                record_item(
                    EvidenceItem(
                        canonical_skill=entry.canonical_name,
                        category=entry.category.value,
                        source_type="profile_skill",
                        evidence_ref=ref,
                        source_phrase=skill.canonical_skill,
                    )
                )
            else:
                extracted_skill = self._skill_extractor.extract(skill.canonical_skill)
                for found in extracted_skill.skills:
                    phrase = (
                        found.source_phrases[0] if found.source_phrases else found.canonical_name
                    )
                    record_item(
                        EvidenceItem(
                            canonical_skill=found.canonical_name,
                            category=found.category.value,
                            source_type="profile_skill",
                            evidence_ref=ref,
                            source_phrase=phrase,
                        )
                    )

        # 3. Structured experience records.
        for exp in full_profile.experience:
            ref = f"experience:{exp.experience_id}"
            combined = "\n".join(
                part for part in (exp.title, exp.responsibilities, exp.achievements) if part
            )
            for found in self._skill_extractor.extract(combined).skills:
                phrase = found.source_phrases[0] if found.source_phrases else found.canonical_name
                record_item(
                    EvidenceItem(
                        canonical_skill=found.canonical_name,
                        category=found.category.value,
                        source_type="experience",
                        evidence_ref=ref,
                        source_phrase=phrase,
                    )
                )

        # 4. Structured project records.
        for proj in full_profile.projects:
            ref = f"project:{proj.project_id}"
            tech_text = ", ".join(proj.technologies)
            combined = "\n".join(
                part
                for part in (proj.name, proj.description, tech_text, proj.evidence_notes)
                if part
            )
            for found in self._skill_extractor.extract(combined).skills:
                phrase = found.source_phrases[0] if found.source_phrases else found.canonical_name
                record_item(
                    EvidenceItem(
                        canonical_skill=found.canonical_name,
                        category=found.category.value,
                        source_type="project",
                        evidence_ref=ref,
                        source_phrase=phrase,
                    )
                )

        return {name: tuple(items) for name, items in sorted(collected.items())}

    def match(
        self,
        job_with_requirements: JobDescriptionWithRequirements,
        full_profile: FullCandidateProfile,
        resume: ResumeDocument,
    ) -> MatchReport:
        """Evaluate active JD requirements against aggregated candidate evidence."""
        evidence_map = self.aggregate_evidence(full_profile, resume)
        vocab = self._skill_extractor.vocabulary
        job_id = job_with_requirements.job.job_id
        resume_id = resume.resume_id

        results: list[MatchResult] = []
        non_skill_reqs: list[JobRequirement] = []
        matched_count = 0
        partial_count = 0
        missing_count = 0

        for req in job_with_requirements.active_requirements:
            lookup = vocab.lookup_term(req.canonical_skill_or_criterion)
            if lookup is None:
                non_skill_reqs.append(req)
                continue

            entry, _ = lookup
            canonical = entry.canonical_name
            items = evidence_map.get(canonical, ())
            resume_items = tuple(item for item in items if item.source_type == "resume")
            profile_items = tuple(item for item in items if item.source_type != "resume")

            refs = tuple(item.evidence_ref for item in items)
            phrases: list[str] = []
            for item in items:
                if item.source_phrase not in phrases:
                    phrases.append(item.source_phrase)

            if resume_items:
                status = MatchStatus.MATCHED
                matched_count += 1
                if profile_items:
                    explanation = (
                        f"Direct evidence for '{canonical}' was found in the resume "
                        f"and structured profile ({len(items)} source reference(s))."
                    )
                else:
                    explanation = (
                        f"Direct evidence for '{canonical}' was found in the uploaded resume."
                    )
            elif profile_items:
                status = MatchStatus.PARTIAL
                partial_count += 1
                explanation = (
                    f"'{canonical}' is documented in the structured profile but was not found "
                    f"in the uploaded resume text."
                )
            else:
                status = MatchStatus.MISSING
                missing_count += 1
                explanation = (
                    f"No documented evidence for '{canonical}' was found in the provided "
                    f"profile or resume (vocabulary v{self.vocab_version})."
                )

            results.append(
                MatchResult(
                    match_id=_deterministic_match_id(
                        job_id,
                        resume_id,
                        req.requirement_id,
                        self.vocab_version,
                    ),
                    job_id=job_id,
                    resume_id=resume_id,
                    requirement_id=req.requirement_id,
                    canonical_skill_or_criterion=canonical,
                    category=entry.category.value,
                    status=status,
                    evidence_refs=refs,
                    evidence_ref=refs[0] if refs else None,
                    source_phrases=tuple(phrases),
                    explanation=explanation,
                    vocab_version=self.vocab_version,
                )
            )

        total_usable = len(results)
        if total_usable == 0:
            coverage_status = CoverageStatus.NOT_CALCULABLE
            coverage_pct: float | None = None
        else:
            coverage_status = CoverageStatus.CALCULATED
            coverage_pct = round((matched_count / total_usable) * 100.0, 1)

        methodology_note = (
            f"Deterministic rule-based evidence comparison using controlled skill vocabulary "
            f"v{self.vocab_version}. Skill coverage reflects documented skill overlap only "
            f"and is not a hiring prediction."
        )

        return MatchReport(
            job_id=job_id,
            resume_id=resume_id,
            vocab_version=self.vocab_version,
            coverage_status=coverage_status,
            skill_coverage_pct=coverage_pct,
            matched_count=matched_count,
            partial_count=partial_count,
            missing_count=missing_count,
            total_usable_required_skills=total_usable,
            results=tuple(results),
            non_skill_requirements=tuple(non_skill_reqs),
            methodology_note=methodology_note,
        )
