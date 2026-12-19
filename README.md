# CareerPilot AI

Local-first, deterministic career readiness, resume intelligence, and application preparation platform (MVP).

> **Honesty & Scope Notice:** CareerPilot AI organizes and evaluates documented candidate evidence using deterministic rules and a versioned skill vocabulary. It never invents qualifications, predicts hiring outcomes, or submits applications automatically.

## Current Status

- **Segment 0 (Foundation & Configuration):** Implemented (`careerpilot/foundation/`, tests, tooling, PRD-00)
- **Segments 1–9:** Pending review & approval of Segment 0

See [docs/product/PRD-00-foundation.md](docs/product/PRD-00-foundation.md) for Segment 0 specifications.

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
