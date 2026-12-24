# PRD-09 — Streamlit UI Integration and Release Readiness

| Attribute | Value |
| --- | --- |
| **Product** | CareerPilot AI (MVP v1.0) |
| **Segment** | Segment 9 (Modules 09 / 10) — Streamlit UI Integration & Release Readiness |
| **Status** | Approved for Implementation |
| **Depends On** | Segments 0–8 |
| **Runtime Target** | Python `>=3.12` |

---

## 1. Objective & Scope

Wire all independent services into a cohesive multipage Streamlit application, enforce mandatory disclosures and safe error display at every UI boundary, verify the complete end-to-end journey with automated tests, and finalize local setup, backup/restore, manual data-deletion, and security-boundary documentation.

### In Scope
- Composition root (`careerpilot/ui/context.py`) wiring all repositories, infrastructure stores, and services from `Settings` (zero `streamlit` imports).
- Shared UI components (`careerpilot/ui/components.py`) providing mandatory deterministic/non-ATS disclosures and safe `CareerPilotError` rendering (`error_code`, `user_message`, `corrective_action`, `operation_id`).
- All 7 Streamlit pages under `careerpilot/ui/pages/`:
  1. `candidate_profile.py` — Candidate Profile & evidence CRUD
  2. `resume_intake.py` — Resume Upload & Text Inspector
  3. `job_description.py` — Job Description & Requirement Review
  4. `match_gap.py` — Match & Skill-Gap Analysis
  5. `improvements.py` — Resume Improvement Review
  6. `application_prep.py` — Application Prep & DOCX Export
  7. `data_management.py` — Data Management (manual delete & full wipe controls)
- Multipage entry point `app.py` with startup validation and global safe-error boundary.
- UI layer-boundary architecture test (`tests/unit/ui/test_architecture.py`).
- Automated end-to-end test (`tests/e2e/test_full_journey.py`) covering: Profile → Resume → JD → Match → Gap → Suggestions (Accept/Edit/Reject) → Approved DOCX Export → Manual Submission Confirmation → Manual Cleanup.
- Complete release-ready `README.md` with Windows/Python 3.12 setup, OneDrive warning, backup/restore steps, manual deletion guide, and honest local-prototype security boundaries.

### Out of Scope
- Multi-user authentication, cloud deployment, or remote database hosting.
- Automated job portal submission or scraping.

---

## 2. Layer Boundary Rules

- `careerpilot/ui/` calls application **services** and safe display helpers only — zero raw SQL (`sqlite3`), zero `pypdf`/`docx` parsing, zero direct repository imports inside page modules (composition root `context.py` is the single wiring point).

---

## 3. Acceptance Criteria

1. All 7 required Streamlit pages are implemented and wired from `app.py`.
2. Mandatory disclosures visibly state analysis is deterministic/rule-based, show the active vocabulary version (`v1.0.0`), and clarify skill coverage is not an ATS score or hiring prediction.
3. Exceptions caught at UI boundaries render only `SafeError` fields—never raw tracebacks.
4. Automated E2E journey test passes cleanly using isolated temporary storage and synthetic fixtures, leaving zero files or rows after manual cleanup.
5. `README.md` covers local Windows/Python 3.12 setup, backup/restore, manual data deletion, and honest local-prototype security boundaries.
6. `pytest`, `ruff check .`, `ruff format --check .`, and `mypy careerpilot` exit with code `0` (plus `pip-audit` check reported).
