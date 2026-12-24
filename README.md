# CareerPilot AI

Local-first, deterministic career readiness, resume intelligence, and application preparation platform (MVP v1.0).

> **Honesty & Scope Notice:** CareerPilot AI organizes and evaluates documented candidate evidence using deterministic rules and a versioned controlled skill vocabulary (`v1.0.0`). Skill coverage is **not** an ATS score, shortlisting score, or hiring prediction. It never invents qualifications, fabricates metrics, or submits applications automatically.

## Implementation Status (Segments 0–9 Complete)

| Segment | Module | Status | Spec |
| --- | --- | --- | --- |
| 0 | Foundation & Configuration | Complete | [PRD-00](docs/product/PRD-00-foundation.md) |
| 1 | Skill Intelligence Engine (v1.0.0) | Complete | [PRD-01](docs/product/PRD-01-skill-intelligence.md) |
| 2 | Candidate Profile Management | Complete | [PRD-02](docs/product/PRD-02-candidate-profile.md) |
| 3 | Resume Intake & Document Processing | Complete | [PRD-03](docs/product/PRD-03-resume-intake.md) |
| 4 | Job Description Processing | Complete | [PRD-04](docs/product/PRD-04-job-description.md) |
| 5 | Resume-to-Job Matching Engine | Complete | [PRD-05](docs/product/PRD-05-matching-engine.md) |
| 6 | Skill-Gap Analysis | Complete | [PRD-06](docs/product/PRD-06-skill-gap-analysis.md) |
| 7 | Resume Improvement Engine | Complete | [PRD-07](docs/product/PRD-07-resume-improvement.md) |
| 8 | Application Preparation & DOCX Export | Complete | [PRD-08](docs/product/PRD-08-application-prep.md) |
| 9 | Streamlit UI Integration & Release Readiness | Complete | [PRD-09](docs/product/PRD-09-ui-and-release.md) |

## Local Setup (Windows / PowerShell, Python `>=3.12`)

```powershell
# 1. Create and activate a virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Install runtime + dev + Streamlit UI dependencies
python -m pip install -e ".[dev,ui]"

# 3. Configure local environment overrides (strongly recommended outside OneDrive)
Copy-Item .env.example .env
# Edit .env and set: DATA_DIR=C:/CareerPilotData
```

> **OneDrive Warning:** Do **not** keep a live SQLite database inside a OneDrive-synced folder. Set `DATA_DIR` (or `DB_PATH`) in `.env` to a normal local directory such as `C:/CareerPilotData`.

## Running the Application

```powershell
streamlit run app.py
```

The multipage app provides 7 workflows:
1. **Candidate Profile** — structured profile, skills, experience, projects, education CRUD
2. **Resume Upload & Inspector** — validated PDF/DOCX upload, untouched original storage, extracted text inspection
3. **Job Description & Review** — paste JD text, deterministic extraction, confirm/edit/remove/add requirements
4. **Match & Skill-Gap Analysis** — deterministic coverage % (`not_calculable` when 0 usable skills) and 3-tier gap breakdown
5. **Resume Improvement Review** — evidence-linked suggestions with `[insert verified metric]` placeholders and Accept / Edit / Reject controls
6. **Application Prep & DOCX Export** — approved-only `.docx` draft export, download button, official-portal checklist, manual submission confirmation
7. **Data Management** — manual per-entity delete and confirmed full local wipe

## Backup & Restore

All runtime state lives under `DATA_DIR` (`careerpilot.db`, `uploads/`, `exports/`, and optional `logs/`):
- **Backup:** Stop the Streamlit app, then copy `DATA_DIR` (e.g., `C:\CareerPilotData`) to a secure local backup folder.
- **Restore:** Stop the app, replace `DATA_DIR` with your backup copy, and restart `streamlit run app.py`.

## Manual Data Deletion

- **In-app:** Use **Page 7 (Data Management)** to delete individual job descriptions, profiles (including associated uploaded resumes and exported drafts), or run the confirmed **Full Manual Wipe**.
- **On disk:** Stop the app and delete `DATA_DIR` directly if you want to remove all local state completely.

## Local-Prototype Security Boundaries

- **Single-user local MVP:** No authentication, user accounts, RBAC, or multi-tenant isolation. Do not expose this Streamlit instance directly to the public internet.
- **Parameterized SQL:** All SQLite repositories use `?` parameter binding exclusively with `PRAGMA foreign_keys = ON`.
- **Upload & path safety:** PDF/DOCX magic bytes, structure, size (default 5 MB), page count (default 20), ZIP expansion limits, and macro rejection are enforced. Files use UUID names strictly inside `DATA_DIR/uploads` and `DATA_DIR/exports`.
- **Untrusted text & no OCR:** Resumes and JDs are treated strictly as inert data. Scanned/image-only PDFs are rejected with an explicit message that OCR is unsupported in MVP.
- **PII-safe logging & errors:** Logs redact emails, phones, tokens, and blocked payload keys. UI error boundaries render `SafeError` payloads only (`showErrorDetails = "none"`).

## Quality & Security Checks

```powershell
pytest -v
ruff check .
ruff format --check .
mypy careerpilot
pip-audit
```

## Architecture & Layer Rules

- `careerpilot/foundation/` — settings, idempotent PII-safe logging, typed exceptions/safe errors. Imports no sibling layers.
- `careerpilot/domain/` — pure-Python models, bundled versioned skill vocabulary (`careerpilot/domain/data/skills_v1.json`), normalization, JD extraction, matching, gap analysis, improvements, and application package rules.
- `careerpilot/repositories/` — SQLite connection management, versioned migrations (`v1`–`v5`), and 100% parameterized repositories.
- `careerpilot/infrastructure/` — safe local file storage, PDF/DOCX extraction, and DOCX draft export.
- `careerpilot/services/` — workflow orchestration, `operation_context`, and PII-free logging.
- `careerpilot/ui/` — composition root (`context.py`), shared disclosures/safe errors (`components.py`), and 7 Streamlit pages (`pages/`). Pages call services only.
