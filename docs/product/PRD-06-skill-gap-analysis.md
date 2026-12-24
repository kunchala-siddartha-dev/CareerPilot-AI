# PRD-06 — Skill-Gap Analysis

| Attribute | Value |
| --- | --- |
| **Product** | CareerPilot AI (MVP v1.0) |
| **Segment** | Segment 6 (Module 06) — Skill-Gap Analysis |
| **Status** | Approved for Implementation |
| **Depends On** | Segment 0 (Foundation) & Segment 5 (Matching Engine) |
| **Blocks** | Segment 7 (Resume Improvement Engine) & Segment 9 (UI Integration) |
| **Runtime Target** | Python `>=3.12` |

---

## 1. Objective & Scope

Transform raw `MatchReport` / `MatchResult` data into a clear, honest three-tier breakdown (`Matched`, `Partially Matched`, `Missing Evidence`) with plain-language explanations citing exact source evidence, clarification prompts for review items, and strict fairness/truthfulness guardrails.

### In Scope
- Immutable domain models (`GapTier`, `GapItem`, `GapAnalysisReport`) under `careerpilot/domain/gap_analysis.py`.
- Pure-Python `GapAnalyzer.analyze(match_report) -> GapAnalysisReport`.
- Three-tier grouping:
  - `matched`: direct canonical/alias evidence in uploaded resume (plus optional profile refs).
  - `partially_matched`: documented rule basis only (profile-only evidence absent from uploaded resume).
  - `missing_evidence`: not currently evidenced in provided materials.
- Non-empty, source-citing plain-language explanations for every item and candidate clarification prompts for partial/missing items.
- Fairness & truthfulness notice confirming gaps reflect missing documentation, never inability, with zero inference of sensitive attributes.
- Unit tests covering categorization, non-empty explanations, source citations, fairness phrasing checks, and determinism.

### Out of Scope
- Generating resume wording rewrites (Segment 7).
- Inferring sensitive/demographic attributes or judging candidate competence.
- ATS scores or hiring predictions.

---

## 2. Acceptance Criteria

1. Every `MatchResult` maps deterministically into exactly one of `matched`, `partially_matched`, or `missing_evidence`.
2. Every `GapItem` has a non-empty `explanation` citing exact `source_phrases`/`evidence_refs` where present.
3. Missing items use honest `'not currently evidenced in provided materials'` phrasing and never claim inability or lack of skill.
4. Partial and missing items set `needs_candidate_review=True` with non-empty clarification prompts.
5. `fairness_notice` states clearly that gaps reflect documentation only and performs zero sensitive-attribute inference.
6. `pytest`, `ruff check .`, `ruff format --check .`, and `mypy careerpilot` exit with code `0`.
