"""Pure-Python three-tier skill-gap analyzer with fairness and truthfulness guardrails."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from careerpilot.domain.matching import CoverageStatus, MatchReport, MatchResult, MatchStatus

FORBIDDEN_ABILITY_PHRASES: tuple[str, ...] = (
    "you lack",
    "lacks the skill",
    "does not know",
    "cannot do",
    "incapable",
    "inability",
    "unqualified",
    "not skilled in",
    "ats score",
    "hiring probability",
)


class GapTier(StrEnum):
    """Three-tier evidence classification for skill-gap reporting."""

    MATCHED = "matched"
    PARTIALLY_MATCHED = "partially_matched"
    MISSING_EVIDENCE = "missing_evidence"


@dataclass(frozen=True, slots=True)
class GapItem:
    """Single explainable skill-gap item citing exact evidence references and guidance."""

    match_id: str
    requirement_id: str
    criterion: str
    category: str
    tier: GapTier
    basis: str
    explanation: str
    evidence_refs: tuple[str, ...]
    source_phrases: tuple[str, ...]
    needs_candidate_review: bool
    clarification_prompt: str | None


@dataclass(frozen=True, slots=True)
class GapAnalysisReport:
    """Complete deterministic three-tier skill-gap breakdown derived from a MatchReport."""

    job_id: str
    resume_id: str
    vocab_version: str
    coverage_status: CoverageStatus
    skill_coverage_pct: float | None
    matched: tuple[GapItem, ...]
    partially_matched: tuple[GapItem, ...]
    missing_evidence: tuple[GapItem, ...]
    manual_review_criteria: tuple[str, ...]
    fairness_notice: str

    @property
    def all_items(self) -> tuple[GapItem, ...]:
        """Return all analyzed items across all three tiers in deterministic order."""
        return (*self.matched, *self.partially_matched, *self.missing_evidence)

    @property
    def review_items(self) -> tuple[GapItem, ...]:
        """Return items flagged for candidate clarification or review."""
        return tuple(item for item in self.all_items if item.needs_candidate_review)


class GapAnalyzer:
    """Transforms a MatchReport into honest, explainable skill-gap groupings."""

    def analyze(self, report: MatchReport) -> GapAnalysisReport:
        """Classify match results into matched, partially matched, and missing evidence."""
        matched: list[GapItem] = []
        partial: list[GapItem] = []
        missing: list[GapItem] = []

        for result in report.results:
            if result.status is MatchStatus.MATCHED:
                matched.append(self._build_matched_item(result))
            elif result.status is MatchStatus.PARTIAL:
                partial.append(self._build_partial_item(result))
            else:
                missing.append(self._build_missing_item(result))

        manual_criteria = tuple(
            req.canonical_skill_or_criterion for req in report.non_skill_requirements
        )

        fairness_notice = (
            "Gap items indicate requirements that are not currently evidenced in provided "
            "materials—never proof that a candidate is unable to perform a skill. "
            "No sensitive or demographic attributes are inferred."
        )

        return GapAnalysisReport(
            job_id=report.job_id,
            resume_id=report.resume_id,
            vocab_version=report.vocab_version,
            coverage_status=report.coverage_status,
            skill_coverage_pct=report.skill_coverage_pct,
            matched=tuple(matched),
            partially_matched=tuple(partial),
            missing_evidence=tuple(missing),
            manual_review_criteria=manual_criteria,
            fairness_notice=fairness_notice,
        )

    @staticmethod
    def _format_citations(result: MatchResult) -> str:
        phrases = ", ".join(f"'{phrase}'" for phrase in result.source_phrases[:3])
        refs = ", ".join(result.evidence_refs[:4])
        if phrases and refs:
            return f"Matched phrase(s): {phrases}. Source(s): {refs}."
        if refs:
            return f"Source(s): {refs}."
        return ""

    def _build_matched_item(self, result: MatchResult) -> GapItem:
        citation = self._format_citations(result)
        explanation = (
            f"Direct evidence for '{result.canonical_skill_or_criterion}' was found in the "
            f"uploaded resume (vocabulary v{result.vocab_version})."
        )
        if citation:
            explanation = f"{explanation} {citation}"

        return GapItem(
            match_id=result.match_id,
            requirement_id=result.requirement_id,
            criterion=result.canonical_skill_or_criterion,
            category=result.category,
            tier=GapTier.MATCHED,
            basis="direct_resume_evidence",
            explanation=explanation,
            evidence_refs=result.evidence_refs,
            source_phrases=result.source_phrases,
            needs_candidate_review=False,
            clarification_prompt=None,
        )

    def _build_partial_item(self, result: MatchResult) -> GapItem:
        citation = self._format_citations(result)
        explanation = (
            f"'{result.canonical_skill_or_criterion}' is documented in your structured profile "
            f"but is not currently evidenced in the uploaded resume text."
        )
        if citation:
            explanation = f"{explanation} {citation}"

        prompt = (
            f"Confirm whether you want to surface your documented "
            f"'{result.canonical_skill_or_criterion}' experience in the resume draft."
        )
        return GapItem(
            match_id=result.match_id,
            requirement_id=result.requirement_id,
            criterion=result.canonical_skill_or_criterion,
            category=result.category,
            tier=GapTier.PARTIALLY_MATCHED,
            basis="profile_only_absent_from_resume",
            explanation=explanation,
            evidence_refs=result.evidence_refs,
            source_phrases=result.source_phrases,
            needs_candidate_review=True,
            clarification_prompt=prompt,
        )

    @staticmethod
    def _build_missing_item(result: MatchResult) -> GapItem:
        explanation = (
            f"'{result.canonical_skill_or_criterion}' is not currently evidenced in provided "
            f"materials (structured profile or uploaded resume, vocabulary "
            f"v{result.vocab_version}). This reflects missing documentation only, not ability."
        )
        prompt = (
            f"Do you have verifiable experience with '{result.canonical_skill_or_criterion}' "
            f"that was omitted from your profile or resume? Add evidence only if accurate."
        )
        return GapItem(
            match_id=result.match_id,
            requirement_id=result.requirement_id,
            criterion=result.canonical_skill_or_criterion,
            category=result.category,
            tier=GapTier.MISSING_EVIDENCE,
            basis="not_evidenced_in_provided_materials",
            explanation=explanation,
            evidence_refs=(),
            source_phrases=(),
            needs_candidate_review=True,
            clarification_prompt=prompt,
        )
