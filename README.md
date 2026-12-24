# CareerPilot AI

Local-first, deterministic career readiness, resume intelligence, and application preparation platform (MVP).

> **Honesty & Scope Notice:** CareerPilot AI organizes and evaluates documented candidate evidence using deterministic rules and a versioned skill vocabulary. It never invents qualifications, predicts hiring outcomes, or submits applications automatically.

## Current Status

- **Segment 0 (Foundation & Configuration):** Implemented (`careerpilot/foundation/`, tests, tooling, PRD-00)
- **Segment 1 (Skill Intelligence Engine):** Implemented (`careerpilot/domain/`, v1.0.0 SWE/Data/Cloud vocabulary, tests, PRD-01)
- **Segment 2 (Candidate Profile Management):** Implemented (`careerpilot/domain/profile_models.py`, `careerpilot/repositories/`, `careerpilot/services/`, SQLite migrations, tests, PRD-02)
- **Segment 3 (Resume Intake & Document Processing):** Implemented (`careerpilot/domain/resume_models.py`, `careerpilot/infrastructure/`, `resume_repository.py`, `resume_service.py`, migration v2, tests, PRD-03)
- **Segment 4 (Job Description Processing):** Implemented (`careerpilot/domain/jd_models.py`, `jd_extractor.py`, `jd_repository.py`, `jd_service.py`, migration v3, tests, PRD-04)
- **Segment 5 (Resume-to-Job Matching Engine):** Implemented (`careerpilot/domain/matching.py`, `careerpilot/services/match_service.py`, tests, PRD-05)
- **Segment 6 (Skill-Gap Analysis):** Implemented (`careerpilot/domain/gap_analysis.py`, tests, PRD-06)
- **Segment 7 (Resume Improvement Engine):** Implemented (`careerpilot/domain/improvements.py`, `improvement_repository.py`, `improvement_service.py`, migration v4, tests, PRD-07)
- **Segments 8–9:** Pending

See [PRD-00](docs/product/PRD-00-foundation.md), [PRD-01](docs/product/PRD-01-skill-intelligence.md), [PRD-02](docs/product/PRD-02-candidate-profile.md), [PRD-03](docs/product/PRD-03-resume-intake.md), [PRD-04](docs/product/PRD-04-job-description.md), [PRD-05](docs/product/PRD-05-matching-engine.md), [PRD-06](docs/product/PRD-06-skill-gap-analysis.md), and [PRD-07](docs/product/PRD-07-resume-improvement.md) for specifications.

## Local Setup (Windows / PowerShell)

```powershell
# 1. Create and activate a virtual environment (Python >= 3.12)
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Install foundation + dev dependencies
python -m pip install -e ".[dev]"

# 3. Optional: install Streamlit UI shell
python -m pip install -e ".[ui]"

# 4. Optional: configure local environment overrides
Copy-Item .env.example .env
```

> **OneDrive Warning:** If this repository lives inside a OneDrive-synced folder, set `DATA_DIR` in `.env` to a non-synced local path (for example `C:/CareerPilotData`) before enabling SQLite storage in Segment 2.

## Quality & Security Checks

```powershell
pytest
ruff check .
ruff format --check .
mypy careerpilot
pip-audit
```

## Running the Foundation Shell

```powershell
streamlit run app.py
```

## Configuration Precedence

Lowest to highest priority:
1. Built-in defaults (`Settings` model)
2. `.env` file (when enabled and present)
3. OS environment variables
4. Explicit overrides passed to `load_settings(...)`

## Layer Rules

- `careerpilot/foundation/` holds settings, idempotent PII-safe logging, and typed exceptions/safe errors.
- It must never import `streamlit`, `domain`, `services`, `repositories`, `infrastructure`, or `ui`.
- `careerpilot/domain/` holds pure-Python domain logic, profile models/validation, and the bundled versioned skill vocabulary (`careerpilot/domain/data/skills_v1.json`).
- It may import the standard library and `careerpilot.foundation`, and must never import `streamlit`, `sqlite3`, `pypdf`, `docx`, `services`, `repositories`, `infrastructure`, or `ui`.
- `careerpilot/repositories/` holds SQLite connection management, schema migrations, and 100% parameterized repositories. It must never import `streamlit`, `services`, `infrastructure`, or `ui`.
- `careerpilot/infrastructure/` holds safe local file storage and PDF/DOCX extraction. It must never import `streamlit`, `sqlite3`, `services`, `repositories`, or `ui`.
- `careerpilot/services/` orchestrates domain validation, repositories, infrastructure, operation context, and PII-free logging. It must never import `streamlit`, `sqlite3`, or `ui`.
