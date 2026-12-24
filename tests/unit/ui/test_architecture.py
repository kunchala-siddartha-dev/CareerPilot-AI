"""Layer-boundary enforcement tests for the UI package."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

UI_PAGES_DIR = Path(__file__).resolve().parents[3] / "careerpilot" / "ui" / "pages"

FORBIDDEN_PAGE_IMPORT_PREFIXES = (
    "sqlite3",
    "pypdf",
    "docx",
    "careerpilot.repositories",
    "careerpilot.infrastructure",
)


@pytest.mark.unit
def test_ui_pages_have_no_forbidden_imports() -> None:
    violations: list[str] = []
    for py_file in sorted(UI_PAGES_DIR.rglob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.startswith(FORBIDDEN_PAGE_IMPORT_PREFIXES):
                        violations.append(f"{py_file.name}: import {alias.name}")
            elif (
                isinstance(node, ast.ImportFrom)
                and node.module
                and node.module.startswith(FORBIDDEN_PAGE_IMPORT_PREFIXES)
            ):
                violations.append(f"{py_file.name}: from {node.module}")

    assert violations == [], f"UI page layer boundary violations found: {violations}"
