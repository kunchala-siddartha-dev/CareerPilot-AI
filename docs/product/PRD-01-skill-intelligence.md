# PRD-01 — Skill Intelligence Engine

| Attribute | Value |
| --- | --- |
| **Product** | CareerPilot AI (MVP v1.0) |
| **Segment** | Segment 1 (Module 04) — Skill Intelligence Engine |
| **Status** | Approved for Implementation |
| **Depends On** | Segment 0 (Foundation & Configuration) |
| **Blocks** | Segments 4–5 (JD Processing & Matching Engine) |
| **Runtime Target** | Python `>=3.12` |

---

## 1. Objective & Scope

Build a pure-Python, deterministic, versioned controlled skill vocabulary for **Software Engineering, Data, and Cloud/IT** that normalizes raw text and aliases into canonical skill names with complete source provenance.

### In Scope
- Curated v1.0.0 JSON skill vocabulary bundled separately from user input under `careerpilot/domain/data/skills_v1.json`.
- Immutable domain models (`SkillCategory`, `MatchType`, `SkillEntry`, `SkillVocabulary`, `SkillMention`, `ExtractedSkill`, `SkillExtractionResult`).
- Strict vocabulary schema and ambiguity validation (rejecting invalid categories, malformed versions, empty names/aliases, duplicate canonical names, self-aliases, and colliding aliases across entries).
- Technical-token-safe normalization pipeline preserving characters in skills such as `C++`, `C#`, `.NET`, `Node.js`, `SQL Server`, and `CI/CD`.
- Longest-match non-overlapping span extraction with exact vs. alias classification (`match_type`).
- Deduplication per canonical skill while retaining every matched `source_phrase`, character offset, and `dictionary_version`.
- Unit tests and domain layer-boundary architecture test.

### Out of Scope
- Database storage, caching, or persistence (Segment 2).
- Resume file upload/parsing or JD persistence (Segments 3–4).
- Match percentage calculation or gap analysis (Segments 5–6).
- LLM/ML embeddings or probabilistic skill inference.
- Streamlit UI components (Segment 9).

---

## 2. Layer Boundary Rules

`careerpilot.domain` is a pure-Python domain layer:
- **May import:** Python standard library and `careerpilot.foundation` (e.g., `ValidationError`).
- **Must NOT import:** `streamlit`, `sqlite3`, `pypdf`, `docx`, `careerpilot.services`, `careerpilot.repositories`, `careerpilot.infrastructure`, or `careerpilot.ui`.
- Must perform zero database, network, or user-data filesystem I/O (loads only the bundled static read-only vocabulary resource via `importlib.resources`).

---

## 3. Functional Requirements

### FR-01.1 — Curated Versioned Vocabulary (`skills_v1.json`)
- Schema top-level fields:
  - `dictionary_version`: semantic version string (`"1.0.0"`, validated against `^\d+\.\d+\.\d+$`).
  - `domain`: scope label (`"Software Engineering, Data, and Cloud/IT"`).
  - `skills`: list of skill entries, each containing:
    - `canonical_name`: non-empty canonical display name.
    - `category`: one of `Languages`, `Data/Databases`, `Cloud/DevOps`, `Frameworks`, `Core Engineering`.
    - `aliases`: list of alternate spellings/abbreviations (e.g., `"Py"`, `"Python 3"` -> `"Python"`; `"Postgres"` -> `"PostgreSQL"`; `"K8s"` -> `"Kubernetes"`).
    - `case_sensitive_terms` *(optional)*: subset of that entry's canonical name or aliases that must match case-sensitively to prevent false positives on short English words/letters (e.g., `"C"`, `"R"`, `"Go"`).

### FR-01.2 — Vocabulary Validation (`skill_vocab.py`)
`validate_vocabulary(vocabulary)` / `load_vocabulary_from_dict(data)` shall raise `ValidationError` when:
- Top-level JSON/dict is malformed or missing required keys (`dictionary_version`, `skills`).
- `dictionary_version` is not valid `MAJOR.MINOR.PATCH` format.
- `category` is not one of the 5 allowed `SkillCategory` values.
- Any `canonical_name` or alias is blank after normalization.
- Two entries share the same normalized `canonical_name`.
- An entry contains duplicate normalized aliases or an alias identical to its own normalized canonical name.
- Any normalized alias maps to more than one canonical skill or collides with another entry's normalized canonical name.
- Any item in `case_sensitive_terms` is not present in that entry's canonical name or aliases.

### FR-01.3 — Safe Normalization Pipeline (`skill_normalizer.py`)
- `normalize_token(text)` lowercases, collapses internal whitespace, normalizes Unicode whitespace/dashes safely, and strips surrounding punctuation **without** removing meaningful technical characters (`+`, `#`, `.`, `-`, `/`, `&` inside tokens).
  - Examples: `"  Python   3 "` -> `"python 3"`, `"C++,"` -> `"c++"`, `"C#."` -> `"c#"`, `".NET"` -> `".net"`, `"Node.js!"` -> `"node.js"`, `"SQL\tServer"` -> `"sql server"`.
- `normalize_text(text)` normalizes line endings and repeated whitespace while preserving punctuation and case for exact span extraction.

### FR-01.4 — Deterministic Extraction, Deduplication & Provenance
- `SkillExtractor.extract(text)` returns an immutable `SkillExtractionResult` containing:
  - `dictionary_version`: version string of the vocabulary used.
  - `skills`: deduplicated tuple of `ExtractedSkill` objects sorted by first appearance in text.
  - `mentions`: complete ordered tuple of every matched `SkillMention`.
- Matching rules:
  - Boundary-safe matching prevents substring false positives (e.g., `"Java"` must not match `"JavaScript"`; `"SQL"` must not match `"PostgreSQL"`; `"C"` must not match `"C++"`, `"C#"`, or `"Objective-C"`).
  - Longest-match non-overlapping resolution prefers more specific phrases (e.g., `"SQL Server"` over `"SQL"`, `"ASP.NET Core"` over `".NET"`, `"Spring Boot"` over `"Spring"`, `"Node.js"` over `"Node"`).
  - `match_type` is `"exact"` when `normalize_token(source_phrase) == normalize_token(canonical_name)`, otherwise `"alias"`.
  - Every `SkillMention` retains exact `source_phrase` from the original input text, `(start, end)` offsets, `category`, `match_type`, and `dictionary_version`.
  - Multiple mentions of the same canonical skill collapse into one `ExtractedSkill` entry while preserving all unique `source_phrases`, all `match_types`, and all individual `mentions`.
- Empty/whitespace-only input returns an empty `SkillExtractionResult` with `dictionary_version` attached (never raises).

---

## 4. Non-Functional Requirements

- **Determinism:** Identical input + identical vocabulary always produces identical output ordering and metadata.
- **Immutability:** All domain models use frozen dataclasses with slots and tuple collections.
- **Type Safety:** Passes `mypy --strict` and `ruff` checks (`py312` target).
- **No Fabrication:** Only matches skills explicitly present in the input text and defined in the curated vocabulary.

---

## 5. Acceptance Criteria

1. Default v1.0.0 vocabulary loads cleanly via `load_default_vocabulary()` with zero external dependencies and covers all 5 required categories.
2. Schema validation rejects invalid versions, invalid categories, empty names/aliases, duplicate canonical names, self-aliases, duplicate aliases within an entry, and conflicting aliases across canonical skills.
3. Exact vs. alias classification works accurately (e.g., `"Python"` -> `exact`, `"Py"` / `"Python 3"` -> `alias`, `"Postgres"` -> `alias`, `"K8s"` -> `alias`).
4. Special-character skills (`C++`, `C#`, `.NET`, `Node.js`, `SQL Server`, `CI/CD`) match accurately without mangling or partial-token false positives.
5. False-positive guards prevent `"Java"` in `"JavaScript"`, `"SQL"` in `"PostgreSQL"`, `"C"` in `"C++"`/`"Objective-C"`, and lowercase `"go"`/`"r"`/`"c"` in ordinary prose.
6. Repeated mentions of the same skill deduplicate to one `ExtractedSkill` while retaining every `source_phrase`, `match_type`, offset, and `dictionary_version`.
7. Domain layer-boundary test confirms zero forbidden imports.
8. `pytest`, `ruff check .`, `ruff format --check .`, and `mypy careerpilot` all exit with code `0`.

---

## 6. Deliverables

- `docs/product/PRD-01-skill-intelligence.md`
- `careerpilot/domain/__init__.py`
- `careerpilot/domain/skill_vocab.py`
- `careerpilot/domain/skill_normalizer.py`
- `careerpilot/domain/data/__init__.py`
- `careerpilot/domain/data/skills_v1.json`
- `tests/unit/domain/{__init__,test_architecture,test_skill_vocab,test_skill_normalizer}.py`
- Updated `pyproject.toml` (package-data for bundled JSON vocabulary) and `README.md` status
