"""Unit tests for PDF and DOCX security validation and text extraction."""

from __future__ import annotations

import pytest

from careerpilot.foundation.exceptions import DocumentProcessingError
from careerpilot.infrastructure import extract_docx_text, extract_pdf_text
from tests.fixtures.documents import (
    build_blank_pdf,
    build_docx,
    build_encrypted_pdf,
    build_text_pdf,
    build_zip_with_entries,
)


@pytest.mark.unit
def test_extract_valid_pdf_text_and_pages() -> None:
    pdf = build_text_pdf(
        [
            "Ada Lovelace\nSenior Python Engineer with PostgreSQL and Docker.",
            "Experience\nBuilt deterministic career readiness systems.",
        ]
    )
    extracted = extract_pdf_text(pdf, max_pages=20)
    assert extracted.original_ext == ".pdf"
    assert extracted.page_count == 2
    assert "Ada Lovelace" in extracted.extracted_text
    assert "PostgreSQL" in extracted.extracted_text
    assert "deterministic career readiness" in extracted.extracted_text


@pytest.mark.unit
def test_extract_valid_docx_paragraphs_and_tables() -> None:
    docx_bytes = build_docx(
        paragraphs=["Ada Lovelace", "Python, SQL, Kubernetes"],
        tables=[[["Skill", "Level"], ["PostgreSQL", "Advanced"]]],
    )
    extracted = extract_docx_text(docx_bytes, max_pages=20)
    assert extracted.original_ext == ".docx"
    assert extracted.page_count >= 1
    assert "Ada Lovelace" in extracted.extracted_text
    assert "PostgreSQL | Advanced" in extracted.extracted_text


@pytest.mark.unit
def test_rejects_disguised_and_empty_pdfs() -> None:
    with pytest.raises(DocumentProcessingError) as empty_exc:
        extract_pdf_text(b"")
    assert empty_exc.value.error_code == "EMPTY_FILE"

    for fake_bytes in (b"MZ\x90\x00not-a-pdf", b"Plain text disguised as PDF"):
        with pytest.raises(DocumentProcessingError) as sig_exc:
            extract_pdf_text(fake_bytes)
        assert sig_exc.value.error_code == "INVALID_FILE_SIGNATURE"


@pytest.mark.unit
def test_rejects_corrupt_encrypted_oversized_and_scanned_pdfs() -> None:
    with pytest.raises(DocumentProcessingError) as corrupt_exc:
        extract_pdf_text(b"%PDF-1.4\ncorrupt-body-not-valid")
    assert corrupt_exc.value.error_code == "CORRUPT_PDF"

    encrypted = build_encrypted_pdf("Ada Lovelace Python Engineer Resume Content")
    with pytest.raises(DocumentProcessingError) as enc_exc:
        extract_pdf_text(encrypted)
    assert enc_exc.value.error_code == "ENCRYPTED_PDF"

    too_many_pages = build_text_pdf([f"Page {i} Python Engineer Resume Content" for i in range(21)])
    with pytest.raises(DocumentProcessingError) as page_exc:
        extract_pdf_text(too_many_pages, max_pages=20)
    assert page_exc.value.error_code == "PAGE_LIMIT_EXCEEDED"

    scanned = build_blank_pdf(page_count=2)
    with pytest.raises(DocumentProcessingError) as scan_exc:
        extract_pdf_text(scanned)
    assert scan_exc.value.error_code == "SCANNED_PDF_UNSUPPORTED"
    assert "OCR" in scan_exc.value.user_message


@pytest.mark.unit
def test_rejects_invalid_macro_corrupt_and_empty_docx() -> None:
    with pytest.raises(DocumentProcessingError) as empty_exc:
        extract_docx_text(b"")
    assert empty_exc.value.error_code == "EMPTY_FILE"

    with pytest.raises(DocumentProcessingError) as sig_exc:
        extract_docx_text(b"MZfake-exe-as-docx")
    assert sig_exc.value.error_code == "INVALID_FILE_SIGNATURE"

    with pytest.raises(DocumentProcessingError) as corrupt_exc:
        extract_docx_text(b"PK\x03\x04corrupt-zip-data")
    assert corrupt_exc.value.error_code == "CORRUPT_DOCX"

    plain_zip = build_zip_with_entries({"hello.txt": b"not a docx"})
    with pytest.raises(DocumentProcessingError) as struct_exc:
        extract_docx_text(plain_zip)
    assert struct_exc.value.error_code == "INVALID_DOCX_STRUCTURE"

    macro_docx = build_docx(["Ada Lovelace resume content"], with_macro=True)
    with pytest.raises(DocumentProcessingError) as macro_exc:
        extract_docx_text(macro_docx)
    assert macro_exc.value.error_code == "MACROS_NOT_ALLOWED"

    blank_docx = build_docx(["   ", ""])
    with pytest.raises(DocumentProcessingError) as blank_exc:
        extract_docx_text(blank_docx)
    assert blank_exc.value.error_code == "EMPTY_DOCUMENT"
