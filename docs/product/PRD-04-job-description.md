# PRD-04 — Job Description Processing

| Attribute | Value |
| --- | --- |
| **Product** | CareerPilot AI (MVP v1.0) |
| **Segment** | Segment 4 (Module 03) — Job Description Processing |
| **Status** | Approved for Implementation |
| **Depends On** | Segment 0 (Foundation) & Segment 1 (Skill Intelligence Engine) |
| **Blocks** | Segment 5 (Matching Engine) & Segment 9 (UI Integration) |
| **Runtime Target** | Python `>=3.12` |

---

## 1. Objective & Scope

Accept pasted job-description text, sanitize and normalize it strictly as untrusted inert data, extract reviewable role requirements (canonical skills via Segment 1, plus deterministic experience-year and education rules), and persist editable review states so candidates can confirm, edit, remove, or add requirements before matching.

### In Scope
- Domain models (`ReviewState`, `ALLOWED_REQUIREMENT_CATEGORIES`, `JobDescription`, `JobRequirement`, `JobDescriptionWithRequirements`) and `normalize_jd_text()` under `careerpilot/domain/jd_models.py`.
- Deterministic extractor (`ExtractedRequirement`, `JDRequirementExtractor`) under `careerpilot/domain/jd_extractor.py` composing Segment 1's `SkillExtractor` with rule-based experience-year and education extractors.
- SQLite migration `v3` adding `job_descriptions` and `job_requirements` (`ON DELETE CASCADE`).
- Parameterized `SQLiteJobDescriptionRepository` (`careerpilot/repositories/jd_repository.py`).
- `JobDescriptionService` (`careerpilot/services/jd_service.py`) providing ingestion, retrieval, listing, requirement review actions (`confirm`, `remove`, `update`, `add`), and manual deletion with zero raw JD text in logs.
- Unit, integration, and security tests (synthetic SWE/Data/Cloud JDs, review/override persistence, injection-style untrusted text safety, PII-free logs).

### Out of Scope
- URL fetching, web scraping, or employer portal automation.
- Executing embedded scripts, HTML, links, or prompt-injection instructions.
- Resume-to-JD matching or coverage percentage calculation (Segment 5).
- Streamlit UI forms (Segment 9).

---

## 2. Layer Boundary Rules

- `careerpilot.domain`: pure Python + `careerpilot.foundation` (no `sqlite3`, `streamlit`, `services`, `repositories`, `infrastructure`, `ui`).
- `careerpilot.repositories`: `sqlite3` + `careerpilot.foundation` + `careerpilot.domain`.
- `careerpilot.services`: coordinates domain, repositories, `operation_context`, and safe logging.

---

## 3. Functional Requirements

### FR-04.1 — Input Validation & Normalization (`jd_models.py`)
- Reject non-string, empty/whitespace-only, or oversized (`> 50,000` chars) `raw_text` with `ValidationError`.
- Strip unsafe ASCII control characters (preserving `\t`, `\n`, `\r`).
- Normalize line endings (`\r\n`/`\r` → `\n`), Unicode bullets (`•`, `·`, `▪`, `◦`, `‣`, `⁃`) at line starts to `- `, horizontal whitespace, and excessive blank lines (`>= 3` → `\n\n`).
- Preserve raw pasted text in `raw_text` (immutable) alongside `normalized_text`.
- Optional `title` and `company` fields trimmed and length-capped (max `200` chars).

### FR-04.2 — Deterministic Requirement Extraction (`jd_extractor.py`)
- **Skills:** Uses Segment 1's `SkillExtractor` on `normalized_text` to extract deduplicated canonical skills, mapping each to its `SkillCategory` and first-seen exact `source_phrase`.
- **Experience Years:** Rule-based regex extraction for stated years of experience (e.g., `"3+ years of experience"`, `"2-4 years of Python experience"`, `"at least 5 years"`), producing normalized criteria like `"3+ years experience"` or `"2-4 years experience"` with exact `source_phrase` and category `"Experience"`.
- **Education Criteria:** Rule-based detection for Bachelor's (`B.S.`, `B.Sc.`, `B.Tech`, `B.E.`, `Bachelor's degree`), Master's (`M.S.`, `M.Sc.`, `M.Tech`, `M.E.`, `MBA`, `Master's degree`), and Doctorate (`Ph.D.`, `PhD`, `Doctorate`), deduplicated per canonical degree level with category `"Education"` and exact `source_phrase`.
- All extracted requirements start with `review_state = "detected"`.

### FR-04.3 — Review & Override Workflow (`jd_service.py`)
- `review_state` values: `detected`, `confirmed`, `removed`, `user_added`.
- Candidates can:
  - `confirm_requirement(job_id, requirement_id)` → sets `review_state = "confirmed"`.
  - `remove_requirement(job_id, requirement_id)` → sets `review_state = "removed"` (soft removal).
  - `update_requirement(job_id, requirement_id, ...)` → updates criterion, category, optional `source_phrase`; promotes `detected` to `confirmed` (preserves `user_added`).
  - `add_requirement(job_id, ...)` → creates a new requirement with `review_state = "user_added"`.
- Cross-job mutations (mismatched `job_id` / `requirement_id`) raise `NotFoundError`.
- `delete_job_description(job_id)` cascades removal of all associated `job_requirements`.

### FR-04.4 — Untrusted Data Boundary
- JD text is processed strictly as inert strings.
- Embedded SQL injection, script tags, URLs, or prompt-injection phrases (e.g., `"Ignore previous instructions..."`) are never fetched, evaluated, or executed.

---

## 4. Acceptance Criteria

1. Empty, whitespace-only, and `>50,000`-char JDs raise `ValidationError`.
2. Unicode bullets, CRLF endings, and redundant whitespace normalize cleanly without losing semantic meaning.
3. Synthetic SWE, Data, and Cloud JDs deterministically extract canonical skills, experience-year criteria, and education criteria with exact `source_phrase` provenance.
4. Confirm, remove, edit, and add review actions persist across reads and reject cross-job IDs.
5. Injection-style JD text (SQLi, `<script>`, URLs, prompt-injection text) is stored and processed safely as inert text.
6. Service logs exclude raw/normalized JD text and requirement wording, logging operation IDs, opaque IDs, states, and counts only.
7. `pytest`, `ruff check .`, `ruff format --check .`, and `mypy careerpilot` exit with code `0`.
