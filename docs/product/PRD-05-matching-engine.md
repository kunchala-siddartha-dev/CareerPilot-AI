# PRD-05 — Resume-to-Job Matching Engine

| Attribute | Value |
| --- | --- |
| **Product** | CareerPilot AI (MVP v1.0) |
| **Segment** | Segment 5 (Module 05) — Resume-to-Job Matching Engine |
| **Status** | Approved for Implementation |
| **Depends On** | Segment 0 (Foundation) & Segment 1 (Skill Intelligence Engine) |
| **Blocks** | Segment 6 (Skill-Gap Analysis), Segment 7–9 |
| **Runtime Target** | Python `>=3.12` |

---

## 1. Objective & Scope

Deterministically compare normalized candidate evidence (structured profile records plus extracted resume text) against reviewed, non-removed job requirements and compute an explainable skill coverage percentage with full source provenance and vocabulary version metadata.

### In Scope
- Immutable matching domain models (`MatchStatus`, `CoverageStatus`, `EvidenceItem`, `MatchResult`, `MatchReport`) under `careerpilot/domain/matching.py`.
- Pure-Python `MatchingEngine` aggregating evidence from `FullCandidateProfile` (`profile_skill`, `experience`, `project`) and `ResumeDocument` (`resume`).
- Deterministic coverage formula: `round((matched_count / total_usable_required_skills) * 100.0, 1)`, returning `coverage_status = "not_calculable"` and `skill_coverage_pct = None` when `total_usable_required_skills == 0`.
- Complete deterministic `match_id` derivation (SHA-256 prefix) so repeated runs produce identical output objects.
- Clear non-ATS disclosure in `methodology_note`.
- `MatchService` (`careerpilot/services/match_service.py`) loading stored entities, enforcing candidate/resume ownership, and logging non-PII operational metadata only.
- Unit and integration tests verifying exact arithmetic, determinism, zero-skill safe handling, profile-only partial evidence, provenance links, and non-ATS phrasing.

### Out of Scope
- Persisting match history tables (computed deterministically on demand in MVP).
- Three-tier gap narratives and clarification prompts (Segment 6).
- Resume wording suggestions (Segment 7).
- ATS scoring, shortlisting scores, or hiring predictions.

---

## 2. Functional Requirements

### FR-05.1 — Evidence Aggregation
Collect normalized canonical skills from all documented candidate sources, preserving exact provenance references:
- `resume:<resume_id>` — skills extracted from `ResumeDocument.extracted_text` via Segment 1 `SkillExtractor`.
- `profile_skill:<skill_id>` — structured `CandidateSkill` rows (matched via `SkillVocabulary.lookup_term` or `SkillExtractor`).
- `experience:<experience_id>` — skills extracted from `ExperienceRecord` `title`, `responsibilities`, and `achievements`.
- `project:<project_id>` — skills extracted from `ProjectRecord` `name`, `description`, `technologies`, and `evidence_notes`.

### FR-05.2 — Requirement Classification & Coverage Formula
- Exclude requirements with `review_state = "removed"`.
- Identify usable required skill requirements (requirements whose normalized label resolves to a canonical skill in the active vocabulary).
- Non-skill requirements (`Experience`, `Education`, `Other`, or custom non-vocabulary entries) are returned separately in `non_skill_requirements` for transparent manual review and excluded from the skill coverage denominator.
- Status assignment per usable skill requirement:
  - `matched`: Direct evidence found in the uploaded resume (may also exist in profile).
  - `partial`: Direct evidence found in structured profile records only, absent from the resume.
  - `missing`: No direct evidence found in either resume or structured profile.
- Formula:
  - `skill_coverage_pct = round((matched_count / total_usable_required_skills) * 100.0, 1)`
  - If `total_usable_required_skills == 0`: `coverage_status = "not_calculable"`, `skill_coverage_pct = None`.

### FR-05.3 — Determinism, Provenance & Guardrails
- `match_id` is deterministically derived from `(job_id, resume_id, requirement_id, vocab_version)`.
- Every `MatchResult` records `evidence_ref` (primary), `evidence_refs` (all), `explanation`, and `vocab_version`.
- Output never uses "ATS score", "shortlisting score", or "hiring probability".

---

## 3. Acceptance Criteria

1. Repeated runs with identical inputs yield byte-for-byte equal `MatchReport` objects.
2. Exact arithmetic verified (e.g., 3 matched of 5 required skills = `60.0%`).
3. Zero usable required skills yields `coverage_status == "not_calculable"` and `skill_coverage_pct is None` without dividing by zero.
4. Resume-evidenced skills classify as `matched`, profile-only skills classify as `partial`, and unevidenced skills classify as `missing` with complete `evidence_ref` provenance.
5. Removed requirements are excluded; non-skill requirements are surfaced separately without corrupting skill coverage %.
6. `MatchService` rejects cross-candidate resume mismatches with `ValidationError` and logs zero PII or raw text.
7. `pytest`, `ruff check .`, `ruff format --check .`, and `mypy careerpilot` exit with code `0`.
