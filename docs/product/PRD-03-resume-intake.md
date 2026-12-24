# PRD-03 — Resume Intake and Document Processing

| Attribute | Value |
| --- | --- |
| **Product** | CareerPilot AI (MVP v1.0) |
| **Segment** | Segment 3 (Module 02) — Resume Intake & Document Processing |
| **Status** | Approved for Implementation |
| **Depends On** | Segment 0 (Foundation & Configuration); integrates with Segment 2 `candidate_profiles` FK |
| **Blocks** | Segments 5–9 |
| **Runtime Target** | Python `>=3.12` |

---

## 1. Objective & Scope

Safely ingest, validate, store, and extract plain text from PDF and DOCX resumes while defending against oversized, malformed, spoofed, encrypted, path-traversal, zip-bomb, or scanned/image-only documents.

### In Scope
- Domain model (`ResumeStatus`, `ResumeDocument`, `ExtractedDocument`) under `careerpilot/domain/resume_models.py`.
- Safe local file storage (`careerpilot/infrastructure/file_store.py`) storing immutable UUID-named originals strictly inside `DATA_DIR/uploads` with resolved-path containment checks.
- PDF extractor (`careerpilot/infrastructure/pdf_extractor.py`) using `pypdf` with `%PDF-` magic-byte check, encryption rejection, page-count limit enforcement, corrupt-file handling, and scanned/image-only PDF detection (clear message that OCR is unsupported in MVP).
- DOCX extractor (`careerpilot/infrastructure/docx_extractor.py`) using `python-docx` with ZIP magic-byte/archive validation, zip-bomb expansion limits, required OOXML entry verification, macro-enabled rejection, and paragraph + table text extraction (never executing macros or active links).
- Unified validation/extraction dispatcher and safe ingestion workflow.
- SQLite migration `v2` (`resume_documents` table with `ON DELETE CASCADE` on `candidate_id`).
- Parameterized `SQLiteResumeRepository` (`careerpilot/repositories/resume_repository.py`).
- `ResumeService` (`careerpilot/services/resume_service.py`) managing upload validation, atomic persistence with rollback cleanup of stored files on DB failure, text inspection, and manual deletion of both DB record and physical file.
- Unit, integration, architecture, and security tests using synthetic PDF/DOCX fixtures.

### Out of Scope
- OCR for scanned/image-only PDFs (explicitly unsupported in MVP).
- Modifying or overwriting original uploaded resume files.
- Extracting/matching skills from resume text (Segment 5).
- DOCX export/tailored drafts (Segment 8).
- Streamlit upload widget UI (Segment 9).

---

## 2. Layer Boundary Rules

| Layer | May Import | Must NOT Import |
| --- | --- | --- |
| `careerpilot.domain` | stdlib, `careerpilot.foundation` | `streamlit`, `sqlite3`, `pypdf`, `docx`, `services`, `repositories`, `infrastructure`, `ui` |
| `careerpilot.infrastructure` | stdlib, `careerpilot.foundation`, `careerpilot.domain`, `pypdf`, `docx` | `streamlit`, `sqlite3`, `services`, `repositories`, `ui` |
| `careerpilot.repositories` | stdlib (incl. `sqlite3`), `careerpilot.foundation`, `careerpilot.domain` | `streamlit`, `services`, `infrastructure`, `ui` |
| `careerpilot.services` | stdlib, `careerpilot.foundation`, `careerpilot.domain`, `careerpilot.repositories`, `careerpilot.infrastructure` | `streamlit`, `sqlite3`, `ui` |

---

## 3. Functional Requirements

### FR-03.1 — Domain Models (`resume_models.py`)
- `ResumeStatus` (`StrEnum`): `PROCESSED = "processed"`.
- `ResumeDocument`:
  - `resume_id`, `candidate_id`, `safe_storage_ref`, `original_ext` (`.pdf` | `.docx`), `file_size_bytes`, `page_count`, `extracted_text`, `status`, `created_at`.
- `ExtractedDocument`: immutable value object carrying `original_ext`, `page_count`, `extracted_text`.

### FR-03.2 — File Security Validation
- Allow only `.pdf` and `.docx` extensions (case-insensitive check from filename basename only; never trust user directory components).
- Reject empty (`0`-byte) files and files exceeding `max_upload_size_mb` (default `5 MB` from `Settings`).
- Verify magic bytes & structure:
  - **PDF:** Starts with `%PDF-` header (reject renamed `.exe`, `.txt`, HTML, etc.); parses cleanly with `pypdf.PdfReader`; rejects encrypted/password-protected PDFs; enforces `page_count <= max_upload_pages` (default `20`).
  - **DOCX:** Starts with ZIP magic bytes (`PK\x03\x04` / `PK\x05\x06` / `PK\x07\x08`); opens as a valid ZIP archive; rejects macro-enabled content (`vbaProject.bin`); verifies required OOXML entries (`[Content_Types].xml`, `word/document.xml`); rejects suspicious zip-bomb archives exceeding max uncompressed bytes or entry count; rejects encrypted/corrupt DOCX files; extracts paragraphs and table cell text without executing macros or following hyperlinks.
- **Scanned / Image-Only PDF Detection:** If `page_count > 0` and extracted non-whitespace characters fall below the minimum threshold (default `20` chars), raise `DocumentProcessingError` (`SCANNED_PDF_UNSUPPORTED`) stating clearly that OCR is unsupported in MVP.
- Reject DOCX files yielding empty/whitespace-only extracted text (`EMPTY_DOCUMENT`).

### FR-03.3 — Safe Local File Storage (`file_store.py`)
- Store uploaded originals inside `<DATA_DIR>/uploads` using generated UUID filenames (`<uuid4_hex><.pdf|.docx>`).
- Ignore all user-supplied path components (neutralizing `../../evil.pdf`, Windows `..\\`, absolute paths, null bytes).
- Always resolve target path and verify `resolved_path.is_relative_to(uploads_dir.resolve())` before writing, reading, or deleting.
- Never overwrite existing files (`O_EXCL` / `"xb"` open mode).
- `delete_file(safe_storage_ref)` safely removes the stored file inside `uploads_dir` and rejects traversal refs.

### FR-03.4 — SQLite Persistence (`v2` migration + `resume_repository.py`)
- Migration `2` (`add_resume_documents_table`) creates `resume_documents` with:
  - `resume_id TEXT PRIMARY KEY`
  - `candidate_id TEXT NOT NULL REFERENCES candidate_profiles(candidate_id) ON DELETE CASCADE`
  - `safe_storage_ref TEXT NOT NULL UNIQUE`
  - `original_ext TEXT NOT NULL CHECK (original_ext IN ('.pdf', '.docx'))`
  - `file_size_bytes INTEGER NOT NULL CHECK (file_size_bytes > 0)`
  - `page_count INTEGER NOT NULL CHECK (page_count >= 0)`
  - `extracted_text TEXT NOT NULL`
  - `status TEXT NOT NULL`
  - `created_at TEXT NOT NULL`
- 100% parameterized SQLite queries.

### FR-03.5 — ResumeService (`resume_service.py`)
- `upload_resume(candidate_id, *, filename, content) -> ResumeDocument`:
  1. Verifies candidate exists (`NotFoundError`).
  2. Validates extension, size, magic bytes, structure, page count, and extracts plain text **before** storing anything on disk (so rejected files never pollute `uploads/`).
  3. Saves original bytes untouched under UUID filename via `LocalFileStore`.
  4. Persists `ResumeDocument` metadata + extracted text; if DB persistence fails, deletes the newly stored file immediately (no orphan files).
  5. Logs operation ID, `candidate_id`, `resume_id`, `original_ext`, `file_size_bytes`, and `page_count` only — **never** original filename or extracted resume text.
- `get_resume(resume_id)`, `list_resumes(candidate_id)`, `get_extracted_text(resume_id)`, `delete_resume(resume_id)` (deletes DB row + physical file on disk).

---

## 4. Security & Privacy Requirements

| ID | Requirement | Verification |
| --- | --- | --- |
| **SEC-03.1** | Magic bytes and internal structure verified; disguised `.exe`/`.txt` rejected. | Security/unit tests |
| **SEC-03.2** | Size (5 MB), page count (20 pages), and ZIP expansion limits enforced. | Unit/security tests |
| **SEC-03.3** | Path traversal filenames (`../../evil.pdf`, `..\\..\\evil.docx`, null bytes) neutralized and rejected on `delete_file`. | Security tests |
| **SEC-03.4** | Original filename and extracted resume text never appear in logs. | Security log test |
| **SEC-03.5** | Manual deletion removes both DB row and stored physical file from disk. | Integration/security test |

---

## 5. Acceptance Criteria

1. Synthetic valid PDF and DOCX fixtures extract text accurately and preserve original bytes untouched on disk.
2. Oversized files (`>5 MB`), `>20`-page PDFs, disguised `.exe`/`.txt` files, encrypted PDFs, corrupt archives, macro-enabled DOCX, and scanned image-only PDFs are all rejected with clear `DocumentProcessingError` codes.
3. Path-traversal filenames are neutralized into UUID filenames strictly inside `uploads_dir`; traversal refs passed to `LocalFileStore.delete_file` or `resolve_path` raise `DocumentProcessingError`.
4. `ResumeService.delete_resume()` removes both the SQLite row and physical file from disk.
5. Captured logs from upload/delete flows contain zero original filenames and zero extracted resume text.
6. Architecture tests confirm zero forbidden cross-layer imports across `domain`, `infrastructure`, `repositories`, and `services`.
7. `pytest`, `ruff check .`, `ruff format --check .`, and `mypy careerpilot` all exit with code `0`.
