"""Layer-boundary enforcement tests for the infrastructure package."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

INFRA_DIR = Path(__file__).resolve().parents[3] / "careerpilot" / "infrastructure"

FORBIDDEN_IMPORT_PREFIXES = (
    "streamlit",
    "sqlite3",
    "careerpilot.services",
    "careerpilot.repositories",
    "careerpilot.ui",
)


@pytest.mark.unit
def test_infrastructure_has_no_forbidden_imports() -> None:
    violations: list[str] = []
    for py_file in sorted(INFRA_DIR.rglob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.startswith(FORBIDDEN_IMPORT_PREFIXES):
                        violations.append(f"{py_file.name}: import {alias.name}")
            elif (
                isinstance(node, ast.ImportFrom)
                and node.module
                and node.module.startswith(FORBIDDEN_IMPORT_PREFIXES)
            ):
                violations.append(f"{py_file.name}: from {node.module}")

    assert violations == [], f"Infrastructure layer boundary violations found: {violations}"
