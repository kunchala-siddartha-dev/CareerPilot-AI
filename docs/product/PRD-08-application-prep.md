# PRD-08 — Application Preparation and DOCX Export

| Attribute | Value |
| --- | --- |
| **Product** | CareerPilot AI (MVP v1.0) |
| **Segment** | Segment 8 (Module 08) — Application Preparation & DOCX Export |
| **Status** | Approved for Implementation |
| **Depends On** | Segment 0 (Foundation) & Segment 7 (Resume Improvement Engine) |
| **Blocks** | Segment 9 (UI Integration & Release Readiness) |
| **Runtime Target** | Python `>=3.12` |

---

## 1. Objective & Scope

Assemble a role-specific application package using strictly candidate-approved content, export a clean Microsoft Word (`.docx`) resume draft into `DATA_DIR/exports` with a safe UUID filename, and provide a candidate-led official submission checklist with manual-only submission confirmation.

### In Scope
- Domain models (`SubmissionStatus`, `ChecklistItem`, `OFFICIAL_SUBMISSION_CHECKLIST`, `ApplicationDraft`, `ApplicationPackage`) under `careerpilot/domain/application_prep.py`.
- Domain guard ensuring `ApplicationPackage` rejects any `pending` or `rejected` suggestion.
- DOCX exporter (`careerpilot/infrastructure/docx_exporter.py`) generating clean structured `.docx` files via `python-docx`, enforcing UUID filenames, strict `exports_dir` containment, safe byte reads, and safe deletion.
- SQLite migration `v5` (`application_drafts` with `ON DELETE CASCADE`).
- Parameterized `SQLiteDraftRepository` (`careerpilot/repositories/draft_repository.py`).
- `ApplicationPrepService` (`careerpilot/services/prep_service.py`) providing `export_draft`, `list_drafts`, `get_draft`, `get_draft_bytes`, `confirm_manual_submission`, `delete_draft` (removes DB row + `.docx` file), and `get_submission_checklist`.

### Out of Scope
- Employer passwords, portal login automation, or automated submission.
- Post-submission tracking (interviews, rejections, offers).
- Modifying original uploaded resume documents.

---

## 2. Acceptance Criteria

1. Exported `.docx` files open cleanly in `python-docx` and contain candidate profile details plus strictly approved (`accepted`/`edited`) suggestions.
2. `pending` and `rejected` suggestions are excluded from both `ApplicationPackage` and the generated `.docx`.
3. Export filenames are UUID-based strictly inside `exports_dir`; traversal refs are rejected.
4. `confirm_manual_submission()` records `submitted_manually` with UTC timestamp only when explicitly invoked.
5. `delete_draft()` deletes both the DB row and the physical `.docx` file from disk.
6. `pytest`, `ruff check .`, `ruff format --check .`, and `mypy careerpilot` exit with code `0`.
