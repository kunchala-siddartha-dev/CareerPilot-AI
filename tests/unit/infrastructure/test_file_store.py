"""Unit tests for LocalFileStore and safe extension parsing."""

from __future__ import annotations

from pathlib import Path

import pytest

from careerpilot.foundation.exceptions import DocumentProcessingError
from careerpilot.infrastructure import LocalFileStore, extract_safe_extension


@pytest.mark.unit
@pytest.mark.parametrize(
    ("filename", "expected"),
    [
        ("resume.pdf", ".pdf"),
        ("MY_RESUME.DOCX", ".docx"),
        ("../../evil/path/resume.pdf", ".pdf"),
        (r"C:\Users\alice\..\..\evil.docx", ".docx"),
    ],
)
def test_extract_safe_extension_ignores_paths(filename: str, expected: str) -> None:
    assert extract_safe_extension(filename) == expected


@pytest.mark.unit
@pytest.mark.parametrize(
    "bad_name",
    ["", "   ", "evil.exe", "resume.txt", "resume", "resume.pdf\x00.exe", ".pdf", ".."],
)
def test_extract_safe_extension_rejects_invalid_or_unsupported(bad_name: str) -> None:
    with pytest.raises(DocumentProcessingError):
        extract_safe_extension(bad_name)


@pytest.mark.unit
def test_file_store_roundtrip_and_manual_delete(tmp_path: Path) -> None:
    store = LocalFileStore(tmp_path / "uploads")
    payload = b"%PDF-1.4\nhello"

    ref = store.save_bytes(payload, extension=".pdf")
    assert ref.endswith(".pdf")
    assert len(ref) == 36
    assert store.exists(ref)
    assert store.read_bytes(ref) == payload

    assert store.delete_file(ref) is True
    assert not store.exists(ref)
    assert store.delete_file(ref) is False


@pytest.mark.unit
@pytest.mark.parametrize(
    "bad_ref",
    [
        "../outside.pdf",
        "..\\outside.pdf",
        "/etc/passwd",
        "subdir/abc.pdf",
        "not-a-uuid.pdf",
        "0" * 32 + ".exe",
        "0" * 32 + ".pdf\x00",
    ],
)
def test_file_store_blocks_traversal_and_invalid_refs(tmp_path: Path, bad_ref: str) -> None:
    store = LocalFileStore(tmp_path / "uploads")
    with pytest.raises(DocumentProcessingError):
        store.resolve_path(bad_ref)
    with pytest.raises(DocumentProcessingError):
        store.delete_file(bad_ref)
