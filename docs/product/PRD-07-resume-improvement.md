# PRD-07 — Resume Improvement Engine

| Attribute | Value |
| --- | --- |
| **Product** | CareerPilot AI (MVP v1.0) |
| **Segment** | Segment 7 (Module 07) — Resume Improvement Engine |
| **Status** | Approved for Implementation |
| **Depends On** | Segment 0 (Foundation) & Segment 6 (Skill-Gap Analysis) |
| **Blocks** | Segment 8 (Application Preparation & DOCX Export) & Segment 9 |
| **Runtime Target** | Python `>=3.12` |

---

## 1. Objective & Scope

Generate targeted, truthful resume wording and emphasis suggestions strictly grounded in verified candidate records and uploaded resume text, with explicit anti-fabrication controls and a review-and-approval state machine that never modifies original uploaded resumes.

### In Scope
- Domain models (`SuggestionStatus`, `APPROVED_SUGGESTION_STATUSES`, `METRIC_PLACEHOLDER`, `ImprovementSuggestion`) under `careerpilot/domain/improvements.py`.
- Pure-Python `ResumeImprovementEngine` cross-referencing `GapAnalysisReport`, `FullCandidateProfile`, and `ResumeDocument`.
- Strict anti-fabrication guardrails:
  - Every suggestion requires a non-empty `source_evidence_ref`.
  - Missing/unverified skills produce **zero** fabricated claims.
  - No synthetic metrics/numbers are ever inserted; unquantified experience/project bullets append `"[insert verified metric]"` and set `requires_metric_confirmation=True`.
- Canonical terminology alignment suggestions when the uploaded resume matched a requirement via an alias (e.g., `Postgres` → `PostgreSQL`, `K8s` → `Kubernetes`).
- SQLite migration `v4` (`improvement_suggestions` with `ON DELETE CASCADE` to `job_descriptions` and `resume_documents`).
- Parameterized `SQLiteImprovementRepository` (`careerpilot/repositories/improvement_repository.py`).
- `ImprovementService` (`careerpilot/services/improvement_service.py`) providing generation, listing, approved-only filtering (`accepted` / `edited`), `accept`, `edit`, `reject`, and `delete` actions without touching original resumes or logging raw wording.

### Out of Scope
- Editing or overwriting original PDF/DOCX uploads on disk.
- Generating unverified skills, dates, employers, or numeric outcomes.
- DOCX draft assembly/export (Segment 8).

---

## 2. Acceptance Criteria

1. Every generated `ImprovementSuggestion` carries a non-empty `source_evidence_ref`.
2. Zero suggestions are generated for unverified `missing_evidence` skills.
3. Unquantified experience/project suggestions include `"[insert verified metric]"` and inject zero fabricated numbers.
4. Alias-matched skills generate terminology alignment suggestions linked to `resume:<resume_id>`.
5. Approval state machine (`pending`, `accepted`, `edited`, `rejected`) persists cleanly; `list_approved_suggestions()` includes only `accepted` and `edited` items, excluding `pending` and `rejected`.
6. Original `ResumeDocument.extracted_text` remains completely untouched.
7. `pytest`, `ruff check .`, `ruff format --check .`, and `mypy careerpilot` exit with code `0`.
