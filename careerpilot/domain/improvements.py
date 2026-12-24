"""Pure-Python evidence-grounded resume improvement engine with anti-fabrication controls."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from enum import StrEnum

from careerpilot.domain.gap_analysis import GapAnalysisReport
from careerpilot.domain.profile_models import (
    FullCandidateProfile,
    clean_multiline,
    clean_single_line,
)
from careerpilot.domain.resume_models import ResumeDocument
from careerpilot.foundation.exceptions import ValidationError

METRIC_PLACEHOLDER = "[insert verified metric]"
MAX_SUGGESTION_WORDING_LEN = 4_000
MAX_RATIONALE_LEN = 1_000

_QUANTIFIED_METRIC_RE = re.compile(
    r"(?i)(?:\b\d+(?:\.\d+)?\s*%|\$\s?\d+|\b\d+(?:,\d{3})*\+?\s*"
    r"(?:ms|sec|seconds?|mins?|minutes?|hours?|days?|users?|customers?|requests?|rps|qps|"
    r"pipelines?|services?|records?|rows?|x\b))"
)


class SuggestionStatus(StrEnum):
    """Explicit candidate review state for a proposed resume improvement."""

    PENDING = "pending"
    ACCEPTED = "accepted"
    EDITED = "edited"
    REJECTED = "rejected"


APPROVED_SUGGESTION_STATUSES: frozenset[SuggestionStatus] = frozenset(
    {SuggestionStatus.ACCEPTED, SuggestionStatus.EDITED}
)


@dataclass(frozen=True, slots=True)
class ImprovementSuggestion:
    """Single truthful, evidence-linked resume wording or emphasis suggestion."""

    suggestion_id: str
    job_id: str
    resume_id: str
    target_section: str
    proposed_wording: str
    rationale: str
    source_evidence_ref: str
    status: SuggestionStatus = SuggestionStatus.PENDING
    requires_metric_confirmation: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "suggestion_id",
            clean_single_line(self.suggestion_id, field_name="suggestion_id"),
        )
        object.__setattr__(
            self,
            "job_id",
            clean_single_line(self.job_id, field_name="job_id"),
        )
        object.__setattr__(
            self,
            "resume_id",
            clean_single_line(self.resume_id, field_name="resume_id"),
        )
        object.__setattr__(
            self,
            "target_section",
            clean_single_line(self.target_section, field_name="target_section", max_length=100),
        )
        object.__setattr__(
            self,
            "proposed_wording",
            clean_multiline(
                self.proposed_wording,
                field_name="proposed_wording",
                required=True,
                max_length=MAX_SUGGESTION_WORDING_LEN,
            ),
        )
        object.__setattr__(
            self,
            "rationale",
            clean_multiline(
                self.rationale,
                field_name="rationale",
                required=True,
                max_length=MAX_RATIONALE_LEN,
            ),
        )
        ref = clean_single_line(
            self.source_evidence_ref,
            field_name="source_evidence_ref",
            required=True,
            max_length=250,
        )
        if not ref:
            raise ValidationError(
                "Improvement suggestion requires a non-empty source_evidence_ref.",
                error_code="MISSING_EVIDENCE_REF",
                user_message="Every suggestion must link to a verified evidence source.",
            )
        object.__setattr__(self, "source_evidence_ref", ref)
        if not isinstance(self.status, SuggestionStatus):
            try:
                parsed = SuggestionStatus(self.status)
            except ValueError as exc:
                raise ValidationError(
                    f"Unsupported suggestion status: {self.status!r}.",
                    user_message="Invalid suggestion review status.",
                    cause=exc,
                ) from exc
            object.__setattr__(self, "status", parsed)


def _suggestion_id(
    job_id: str,
    resume_id: str,
    target_section: str,
    source_evidence_ref: str,
    criterion: str,
) -> str:
    payload = f"{job_id}|{resume_id}|{target_section}|{source_evidence_ref}|{criterion}".encode()
    return hashlib.sha256(payload).hexdigest()[:16]


def _has_quantified_metric(text: str) -> bool:
    return _QUANTIFIED_METRIC_RE.search(text) is not None


class ResumeImprovementEngine:
    """Generates strictly evidence-linked suggestions without fabricating claims or metrics."""

    def generate(
        self,
        gap_report: GapAnalysisReport,
        full_profile: FullCandidateProfile,
        resume: ResumeDocument,
    ) -> tuple[ImprovementSuggestion, ...]:
        """Cross-reference gap findings, structured profile, and resume to propose edits.

        Never creates suggestions for missing/unverified requirements.
        """
        suggestions: list[ImprovementSuggestion] = []
        exp_by_id = {exp.experience_id: exp for exp in full_profile.experience}
        proj_by_id = {proj.project_id: proj for proj in full_profile.projects}

        # 1. Surface documented profile evidence omitted from the uploaded resume.
        for item in gap_report.partially_matched:
            if not item.evidence_refs:
                continue
            primary_ref = item.evidence_refs[0]
            ref_kind, _, ref_id = primary_ref.partition(":")

            if ref_kind == "experience" and ref_id in exp_by_id:
                exp = exp_by_id[ref_id]
                base_text = (exp.achievements or exp.responsibilities).strip()
                if base_text:
                    snippet = base_text.splitlines()[0].rstrip(".")
                    needs_metric = not _has_quantified_metric(base_text)
                    wording = (
                        f"{snippet}, achieving {METRIC_PLACEHOLDER}."
                        if needs_metric
                        else f"{snippet}."
                    )
                else:
                    needs_metric = True
                    wording = (
                        f"Applied {item.criterion} as {exp.title} at {exp.employer}, "
                        f"achieving {METRIC_PLACEHOLDER}."
                    )
                suggestions.append(
                    ImprovementSuggestion(
                        suggestion_id=_suggestion_id(
                            gap_report.job_id,
                            resume.resume_id,
                            "Experience",
                            primary_ref,
                            item.criterion,
                        ),
                        job_id=gap_report.job_id,
                        resume_id=resume.resume_id,
                        target_section="Experience",
                        proposed_wording=wording,
                        rationale=(
                            f"'{item.criterion}' is documented in your structured experience "
                            f"record ({primary_ref}) but absent from the uploaded resume."
                        ),
                        source_evidence_ref=primary_ref,
                        status=SuggestionStatus.PENDING,
                        requires_metric_confirmation=needs_metric,
                    )
                )
            elif ref_kind == "project" and ref_id in proj_by_id:
                proj = proj_by_id[ref_id]
                base_desc = proj.description.strip().splitlines()[0].rstrip(".")
                needs_metric = not _has_quantified_metric(
                    f"{proj.description}\n{proj.evidence_notes}"
                )
                wording = (
                    f"{proj.name}: {base_desc} (using {', '.join(proj.technologies)}), "
                    f"resulting in {METRIC_PLACEHOLDER}."
                    if needs_metric and proj.technologies
                    else (
                        f"{proj.name}: {base_desc}, resulting in {METRIC_PLACEHOLDER}."
                        if needs_metric
                        else f"{proj.name}: {base_desc}."
                    )
                )
                suggestions.append(
                    ImprovementSuggestion(
                        suggestion_id=_suggestion_id(
                            gap_report.job_id,
                            resume.resume_id,
                            "Projects",
                            primary_ref,
                            item.criterion,
                        ),
                        job_id=gap_report.job_id,
                        resume_id=resume.resume_id,
                        target_section="Projects",
                        proposed_wording=wording,
                        rationale=(
                            f"'{item.criterion}' is documented in your structured project "
                            f"record ({primary_ref}) but absent from the uploaded resume."
                        ),
                        source_evidence_ref=primary_ref,
                        status=SuggestionStatus.PENDING,
                        requires_metric_confirmation=needs_metric,
                    )
                )
            else:
                suggestions.append(
                    ImprovementSuggestion(
                        suggestion_id=_suggestion_id(
                            gap_report.job_id,
                            resume.resume_id,
                            "Skills",
                            primary_ref,
                            item.criterion,
                        ),
                        job_id=gap_report.job_id,
                        resume_id=resume.resume_id,
                        target_section="Skills",
                        proposed_wording=(
                            f"Add verified skill '{item.criterion}' to your Skills section."
                        ),
                        rationale=(
                            f"'{item.criterion}' is recorded in your structured profile "
                            f"({primary_ref}) but was not found in the uploaded resume."
                        ),
                        source_evidence_ref=primary_ref,
                        status=SuggestionStatus.PENDING,
                        requires_metric_confirmation=False,
                    )
                )

        # 2. Propose canonical terminology alignment when matched via alias in the resume.
        for item in gap_report.matched:
            if not item.source_phrases or not item.evidence_refs:
                continue
            matched_phrase = item.source_phrases[0]
            if matched_phrase.casefold() == item.criterion.casefold():
                continue
            primary_ref = item.evidence_refs[0]
            suggestions.append(
                ImprovementSuggestion(
                    suggestion_id=_suggestion_id(
                        gap_report.job_id,
                        resume.resume_id,
                        "Skills",
                        primary_ref,
                        f"align:{item.criterion}",
                    ),
                    job_id=gap_report.job_id,
                    resume_id=resume.resume_id,
                    target_section="Skills",
                    proposed_wording=(
                        f"Clarify '{matched_phrase}' as '{item.criterion} ({matched_phrase})' "
                        f"for clearer alignment with the role wording."
                    ),
                    rationale=(
                        f"Your resume already evidences '{item.criterion}' via the alias "
                        f"'{matched_phrase}' ({primary_ref})."
                    ),
                    source_evidence_ref=primary_ref,
                    status=SuggestionStatus.PENDING,
                    requires_metric_confirmation=False,
                )
            )

        return tuple(suggestions)
