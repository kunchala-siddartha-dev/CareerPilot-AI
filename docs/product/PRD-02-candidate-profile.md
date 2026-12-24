# PRD-02 — Candidate Profile Management

| Attribute | Value |
| --- | --- |
| **Product** | CareerPilot AI (MVP v1.0) |
| **Segment** | Segment 2 (Module 01) — Candidate Profile Management |
| **Status** | Approved for Implementation |
| **Depends On** | Segment 0 (Foundation & Configuration) |
| **Blocks** | Segment 9 (UI Integration); supplies structured evidence to Segments 5–8 |
| **Runtime Target** | Python `>=3.12` |

---

## 1. Objective & Scope

Implement structured candidate profile domain models, strict validation rules, SQLite schema migrations and repositories using 100% parameterized SQL, and a `ProfileService` providing full CRUD and manual delete-anytime controls with zero PII in logs.

### In Scope
- Immutable domain models (`SkillSource`, `CandidateProfile`, `EducationRecord`, `ExperienceRecord`, `ProjectRecord`, `CandidateSkill`, `FullCandidateProfile`) under `careerpilot/domain/profile_models.py`.
- Input validation: email format, ISO date parsing (`YYYY-MM` / `YYYY-MM-DD`), date ordering (`start_date <= end_date` when both provided), whitespace trimming/normalization, and field length bounds.
- Reusable SQLite database manager (`careerpilot/repositories/sqlite_db.py`) with `foreign_keys = ON`, `busy_timeout`, WAL mode for file-backed DBs, and idempotent versioned schema migrations (`schema_migrations`).
- Parameterized SQLite repository (`careerpilot/repositories/profile_repository.py`) covering full CRUD for profiles and all child records plus cascading delete and full manual wipe.
- `ProfileService` (`careerpilot/services/profile_service.py`) managing UUID generation, UTC ISO-8601 timestamps, `operation_context`, validation orchestration, and PII-free operational logging.
- Unit, integration, architecture, and security tests (SQL injection neutrality, cascading delete, PII-free logs).

### Out of Scope
- Resume upload, extraction, or `ResumeDocument` table (Segment 3).
- Job descriptions or matching (Segments 4–5).
- Multi-user authentication, passwords, or tenant isolation.
- Streamlit UI forms (Segment 9).

---

## 2. Layer Boundary Rules

| Layer | May Import | Must NOT Import |
| --- | --- | --- |
| `careerpilot.domain` | stdlib, `careerpilot.foundation` | `streamlit`, `sqlite3`, `pypdf`, `docx`, `services`, `repositories`, `infrastructure`, `ui` |
| `careerpilot.repositories` | stdlib (incl. `sqlite3`), `careerpilot.foundation`, `careerpilot.domain` | `streamlit`, `services`, `ui` |
| `careerpilot.services` | stdlib, `careerpilot.foundation`, `careerpilot.domain`, `careerpilot.repositories` | `streamlit`, `sqlite3`, `ui` |

> **OneDrive Note:** Automated tests must always use isolated temporary databases (`tmp_path`). For interactive local runs, configure `DATA_DIR` / `DB_PATH` in `.env` to a non-OneDrive directory (e.g., `C:/CareerPilotData`).

---

## 3. Functional Requirements

### FR-02.1 — Domain Models & Validation (`profile_models.py`)
- `CandidateProfile`: `candidate_id`, `full_name`, `email`, `phone` (opt), `location` (opt), `created_at`, `updated_at`.
- `EducationRecord`: `education_id`, `candidate_id`, `institution`, `qualification`, `field`, `start_date`, `end_date` (opt), `result` (opt).
- `ExperienceRecord`: `experience_id`, `candidate_id`, `employer`, `title`, `start_date`, `end_date` (opt), `responsibilities`, `achievements`.
- `ProjectRecord`: `project_id`, `candidate_id`, `name`, `description`, `technologies` (`tuple[str, ...]`), `dates` (opt), `evidence_notes`.
- `CandidateSkill`: `skill_id`, `candidate_id`, `canonical_skill`, `proficiency` (opt), `source` (`SkillSource.PROFILE | SkillSource.RESUME`).
- `FullCandidateProfile`: aggregate holding `profile`, `education`, `experience`, `projects`, and `skills`.
- Validation rules (raising `ValidationError`):
  - Required text fields must be non-blank after stripping whitespace.
  - Emails must match a strict practical address pattern (single `@`, valid domain with dot, no spaces/control chars/consecutive dots, max 254 chars) and are stored lowercased.
  - Dates accept `YYYY-MM` or `YYYY-MM-DD` (validated calendar dates); when both `start_date` and `end_date` are present, `start_date <= end_date` is enforced (month-level comparison if either omits the day).
  - Text fields enforce explicit length caps to prevent oversized payloads.
  - Single-line fields collapse internal excess whitespace; multi-line fields normalize line endings while preserving paragraph/bullet structure.

### FR-02.2 — SQLite Schema & Migrations (`sqlite_db.py`)
- Enforce `PRAGMA foreign_keys = ON`, `PRAGMA busy_timeout = 5000`, and `PRAGMA journal_mode = WAL` (for file-backed databases).
- Track applied migrations in `schema_migrations(version, name, applied_at)`.
- Migration `1` (`initial_candidate_profile_schema`) creates:
  - `candidate_profiles`
  - `education_records` (`FOREIGN KEY candidate_id ... ON DELETE CASCADE`)
  - `experience_records` (`FOREIGN KEY candidate_id ... ON DELETE CASCADE`)
  - `project_records` (`FOREIGN KEY candidate_id ... ON DELETE CASCADE`)
  - `candidate_skills` (`FOREIGN KEY candidate_id ... ON DELETE CASCADE`, `UNIQUE(candidate_id, canonical_skill COLLATE NOCASE, source)`)
  - Candidate lookup indexes on child tables.
- Always close connections cleanly on context exit to prevent file locks on Windows.
- Wrap `sqlite3.Error` in `StorageError` without exposing raw SQL statements, internal paths, or candidate PII.

### FR-02.3 — Parameterized Repositories (`profile_repository.py`)
- All queries use `?` parameter binding exclusively; zero string interpolation of user values.
- Support CRUD for `CandidateProfile`, `EducationRecord`, `ExperienceRecord`, `ProjectRecord`, and `CandidateSkill`.
- Support loading `FullCandidateProfile` in one consistent read.
- Support `delete_profile(candidate_id)` (atomic cascade) and `delete_all_profiles()` (full manual wipe).
- Duplicate `(candidate_id, canonical_skill, source)` raises `ValidationError` (`DUPLICATE_SKILL`).

### FR-02.4 — ProfileService & PII-Safe Logging (`profile_service.py`)
- Expose create, get, list, update, and delete methods for profiles and all child record types, plus `get_full_profile(candidate_id)`, `delete_profile(candidate_id)`, and `wipe_all_profiles()`.
- Missing records raise `NotFoundError`.
- Wrap service mutations in `operation_context(...)` and emit INFO logs containing only action names, operation IDs, opaque UUID record IDs, and counts — never candidate names, emails, phones, locations, or narrative text.

---

## 4. Security & Privacy Requirements

| ID | Requirement | Verification |
| --- | --- | --- |
| **SEC-02.1** | 100% parameterized SQL queries across all repositories. | Security test suite with SQL injection payloads |
| **SEC-02.2** | `PRAGMA foreign_keys = ON` enforced on every connection so cascading deletes remove all child rows. | Integration test inspecting row counts across all tables |
| **SEC-02.3** | Logs contain operation IDs, opaque record IDs, and counts only — zero PII. | Security test asserting sentinel PII absent from captured logs |
| **SEC-02.4** | Invalid emails, dates, reversed date ranges, blank required fields, and oversized fields fail cleanly with `ValidationError`. | Unit & negative validation tests |
| **SEC-02.5** | Storage errors wrap `sqlite3.Error` in `StorageError` without leaking raw SQL or paths via `to_safe_error`. | Integration & error contract tests |

---

## 5. Acceptance Criteria

1. All 5 profile entities validate inputs cleanly and reject invalid emails, invalid/reversed dates, blank required values, and oversized strings with `ValidationError`.
2. Schema migrations run idempotently on a fresh temporary SQLite database and enforce foreign-key cascades.
3. Full CRUD lifecycle works for profiles, education, experience, projects, and skills, including `get_full_profile`, cascading `delete_profile`, and `wipe_all_profiles`.
4. SQL injection payloads stored in any text field are persisted and retrieved verbatim as inert text without modifying schema or queries.
5. Captured logs from create/update/delete flows contain `operation_id` and opaque IDs only, with zero candidate PII.
6. Architecture tests confirm zero forbidden cross-layer imports in `domain`, `repositories`, and `services`.
7. `pytest`, `ruff check .`, `ruff format --check .`, and `mypy careerpilot` all exit with code `0`.

---

## 6. Deliverables

- `docs/product/PRD-02-candidate-profile.md`
- `careerpilot/domain/profile_models.py` (exported via `careerpilot/domain/__init__.py`)
- `careerpilot/repositories/{__init__,sqlite_db,profile_repository}.py`
- `careerpilot/services/{__init__,profile_service}.py`
- Tests under `tests/unit/domain/`, `tests/unit/repositories/`, `tests/unit/services/`, `tests/integration/`, and `tests/security/`
- Updated `README.md`
