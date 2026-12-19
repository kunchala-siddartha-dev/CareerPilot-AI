# PRD-00 — Foundation and Project Configuration

| Attribute | Value |
| --- | --- |
| **Product** | CareerPilot AI (MVP v1.0) |
| **Segment** | Segment 0 (Module 00) — Foundation & Configuration |
| **Status** | Drafted & Approved for Implementation |
| **Depends On** | None |
| **Blocks** | Segments 1–9 |
| **Runtime Target** | Python `>=3.12` (verified locally on Python 3.14.7 on Windows) |

---

## 1. Objective & Scope

Establish the foundational infrastructure, repository structure, centralized environment-aware configuration, rerun-safe PII-redacting structured logging, typed exception hierarchy, safe error contract, and automated quality gates for CareerPilot AI.

### In Scope
- Single-root package structure under `careerpilot/foundation/` with zero feature/business logic.
- Centralized configuration loading with strict precedence and startup validation.
- Idempotent structured JSON logging with operation correlation IDs and PII/secret redaction.
- Typed application exception hierarchy mapped to a UI-safe error contract.
- Minimal `app.py` Streamlit shell demonstrating foundation wiring and safe error boundary.
- Project tooling & hygiene: `pyproject.toml`, `requirements.txt`, `.env.example`, `.gitignore`, `.streamlit/config.toml`, `README.md`.
- Automated unit tests covering config precedence, validation errors, idempotent logging, PII redaction, and safe error conversion.

### Out of Scope
- Candidate profile models, SQLite schema, or repositories (Segment 2).
- Skill vocabulary or normalization logic (Segment 1).
- Resume file upload, parsing, or DOCX export (Segments 3 & 8).
- Job description parsing, matching, gap analysis, or improvements (Segments 4–7).
- Full multipage Streamlit UI (Segment 9).
- Multi-user authentication, accounts, tokens, or hosted deployment infrastructure.

---

## 2. Layer Boundary Rules

`careerpilot.foundation` is the lowest layer in the modular monolith:
- **May import:** Python standard library and declared foundation dependencies (`pydantic`, `pydantic-settings`, `python-dotenv`).
- **Must NOT import:** `streamlit`, `careerpilot.domain`, `careerpilot.services`, `careerpilot.repositories`, `careerpilot.infrastructure`, or `careerpilot.ui`.

---

## 3. Functional Requirements

### FR-00.1 — Centralized Configuration (`settings.py`)
The system shall provide a typed, immutable `Settings` model supporting:

| Key | Type | Default | Constraints / Notes |
| --- | --- | --- | --- |
| `APP_ENV` | `"dev" \| "test" \| "prod"` | `"dev"` | Strict enum; invalid values raise `ConfigurationError`. |
| `APP_NAME` | `str` | `"CareerPilot AI"` | Display metadata. |
| `APP_VERSION` | `str` | `"0.1.0"` | Package baseline version. |
| `DATA_DIR` | `Path` | `./data` | Resolved to absolute path. Recommend non-OneDrive path on Windows. |
| `DB_PATH` | `Path \| None` | `<DATA_DIR>/careerpilot.db` | Derived from `DATA_DIR` when omitted. |
| `LOG_DIR` | `Path \| None` | `<DATA_DIR>/logs` | Derived from `DATA_DIR` when omitted. |
| `LOG_LEVEL` | `DEBUG\|INFO\|WARNING\|ERROR\|CRITICAL` | `"INFO"` | Case-insensitive, normalized uppercase. |
| `LOG_TO_FILE` | `bool` | `False` | When `True`, attaches a rotating file handler under `LOG_DIR`. |
| `MAX_UPLOAD_SIZE_MB` | `int` | `5` | Range: `1..50`. |
| `MAX_UPLOAD_PAGES` | `int` | `20` | Range: `1..200`. |

### FR-00.2 — Strict Configuration Precedence
Configuration values shall resolve in strict order from lowest to highest priority:
1. Model defaults
2. Optional `.env` file (only when `use_env_file=True` and the file exists)
3. OS environment variables (`os.environ`)
4. Explicit keyword overrides passed to `load_settings(...)`

Automated tests **must** run cleanly with no `.env` file present (`use_env_file=False`).

### FR-00.3 — Startup Validation & Directory Preparation
- `validate_startup(settings)` shall verify essential invariants:
  - `APP_ENV == "prod"` rejects `LOG_LEVEL == "DEBUG"` (fail fast with `ConfigurationError`).
  - Numeric bounds and derived paths (`db_path`, `log_dir`) are valid resolved `Path` objects.
- `ensure_runtime_dirs(settings)` shall safely create `data_dir`, `data_dir/uploads`, `data_dir/exports`, `log_dir`, and `db_path.parent` (wrapping OS/permission errors in `ConfigurationError`).

### FR-00.4 — Idempotent PII-Safe Structured Logging (`logging.py`)
- Emit single-line JSON log records containing: `timestamp` (UTC ISO-8601), `level`, `logger`, `operation_id`, `message`, and sanitized `extra` metadata.
- Provide `operation_context(operation_id=...)` backed by `contextvars.ContextVar` so multi-step flows share a correlation ID without thread/task leakage.
- Calling `configure_logging(...)` repeatedly (e.g., on every Streamlit script rerun) **must be idempotent** and never attach duplicate handlers.
- Support optional rotating file logging (`RotatingFileHandler`, UTF-8, `maxBytes=5_000_000`, `backupCount=3`).

### FR-00.5 — Typed Exception Hierarchy (`exceptions.py`)
Provide a `CareerPilotError` base class carrying:
- `message`: internal technical detail (logged, never exposed verbatim to UI)
- `error_code`: stable uppercase identifier
- `user_message`: safe plain-language message for end users
- `corrective_action`: actionable next step
- `operation_id`: auto-populated from active operation context if omitted
- `cause`: optional wrapped exception

Required subclasses:
- `ConfigurationError` (`CONFIG_ERROR`)
- `ValidationError` (`VALIDATION_ERROR`)
- `DocumentProcessingError` (`DOCUMENT_PROCESSING_ERROR`)
- `StorageError` (`STORAGE_ERROR`)
- `NotFoundError` (`NOT_FOUND`)
- `ExternalProviderError` (`EXTERNAL_PROVIDER_ERROR`)

### FR-00.6 — Consistent Safe Error Contract
- Provide immutable `SafeError` dataclass with `{error_code, user_message, corrective_action, operation_id}` and `.to_dict()`.
- Provide `to_safe_error(exc, *, operation_id=None) -> SafeError`:
  - Maps `CareerPilotError` instances to their safe user-facing attributes.
  - Maps all unexpected exceptions to generic `INTERNAL_ERROR` without exposing stack traces, internal paths, or raw exception strings.

### FR-00.7 — Streamlit Safe Error Display Configuration
- `.streamlit/config.toml` shall configure `client.showErrorDetails = "none"` and disable usage telemetry so raw Python tracebacks are not rendered in production UI.
- `app.py` shall act as a minimal Foundation status shell wrapping startup inside a `try/except` boundary rendering only `SafeError`.

---

## 4. Security & Privacy Requirements

| ID | Requirement | Verification |
| --- | --- | --- |
| **SEC-00.1** | No secrets hardcoded in source code; `.env.example` holds placeholders only. | Repo inspection + `.gitignore` test |
| **SEC-00.2** | `.gitignore` excludes `.env`, `.env.*` (except `.env.example`), `.venv/`, `data/`, `logs/`, `*.db`, `*.db-wal`, `*.db-shm`, `uploads/`, `exports/`. | `.gitignore` check |
| **SEC-00.3** | Logs redact emails, phone numbers, bearer tokens/API keys, and blocked PII/secret `extra` keys (`password`, `token`, `secret`, `api_key`, `session_id`, `authorization`, `email`, `phone`, `full_name`, `candidate_name`, `resume_text`, `extracted_text`, `raw_text`, `content`, `filename`, `original_filename`), including `%s`-formatted log arguments. | Automated PII redaction unit tests |
| **SEC-00.4** | Safe error contract never leaks stack traces, internal filesystem paths, or raw unexpected exception text. | Automated `to_safe_error` negative tests |
| **SEC-00.5** | Dependencies declared in `pyproject.toml` and pinned in `requirements.txt`, audited via `pip-audit` when installed. | Manifest inspection & audit check |

---

## 5. Non-Functional Requirements

- **Maintainability:** Strict type hints throughout; passes `mypy` strict-friendly settings and `ruff` lint/format rules targeting `py312`.
- **Testability:** Pure, deterministic unit tests requiring no network access, no external DB, and no `.env` file.
- **No Circular Dependencies:** Enforced by module boundary rules (`foundation` imports nothing from sibling packages).
- **OneDrive Resilience:** `DATA_DIR` / `DB_PATH` / `LOG_DIR` are fully configurable via environment variables; documentation warns against keeping live SQLite files inside cloud-synced folders.

---

## 6. Acceptance Criteria

1. `load_settings()` resolves defaults → `.env` → OS env → explicit overrides accurately without requiring a `.env` file.
2. Invalid settings (e.g., bad `APP_ENV`, bad `LOG_LEVEL`, out-of-range upload limits, `DEBUG` in `prod`) raise `ConfigurationError`.
3. `ensure_runtime_dirs()` creates expected runtime directories cleanly inside an isolated `tmp_path`.
4. Calling `configure_logging()` multiple times produces zero duplicate handlers.
5. Captured JSON logs contain `timestamp`, `level`, `logger`, `operation_id`, and `message`, and redact emails, phone numbers, secrets, and blocked `extra` keys (including inside `%s`-formatted arguments).
6. All 6 exception subclasses inherit from `CareerPilotError` and convert to `SafeError` with stable error codes.
7. Unexpected exceptions convert to generic `INTERNAL_ERROR` with no traceback, path, or raw exception text leaked.
8. `pytest`, `ruff check`, `ruff format --check`, and `mypy` exit with code `0`.

---

## 7. Deliverables

- `docs/product/PRD-00-foundation.md`
- `pyproject.toml`, `requirements.txt`, `.env.example`, `.gitignore`, `.streamlit/config.toml`, `README.md`
- `careerpilot/__init__.py` and `careerpilot/foundation/{__init__,settings,logging,exceptions}.py`
- Minimal `app.py` entry shell
- Unit test suite under `tests/unit/foundation/` + `tests/conftest.py`
