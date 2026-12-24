"""Secure PDF validation and plain-text extraction using pypdf."""

from __future__ import annotations

import io
import re

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from careerpilot.domain.resume_models import MAX_RESUME_TEXT_LEN, ExtractedDocument
from careerpilot.foundation.exceptions import DocumentProcessingError

PDF_MAGIC_PREFIX = b"%PDF-"
DEFAULT_MIN_SCANNED_CHARS = 20

_MULTI_SPACE_RE = re.compile(r"[ \t\f\v]+")
_NEWLINES_RE = re.compile(r"\r\n?|\n")
_MULTI_BLANK_LINES_RE = re.compile(r"\n{3,}")


def _clean_extracted_text(raw: str) -> str:
    normalized = _NEWLINES_RE.sub("\n", raw)
    lines = [_MULTI_SPACE_RE.sub(" ", line).strip() for line in normalized.split("\n")]
    return _MULTI_BLANK_LINES_RE.sub("\n\n", "\n".join(lines)).strip()


def extract_pdf_text(
    content: bytes,
    *,
    max_pages: int = 20,
    min_text_chars: int = DEFAULT_MIN_SCANNED_CHARS,
) -> ExtractedDocument:
    """Validate and extract plain text from a PDF byte payload.

    Rejects spoofed non-PDF content, encrypted PDFs, oversized page counts, corrupt PDFs,
    and likely scanned/image-only PDFs (OCR is unsupported in MVP).
    """
    if not content:
        raise DocumentProcessingError(
            "PDF file content is empty.",
            error_code="EMPTY_FILE",
            user_message="The uploaded PDF file is empty.",
            corrective_action="Select a valid, non-empty PDF resume and try again.",
        )

    if not content.startswith(PDF_MAGIC_PREFIX):
        raise DocumentProcessingError(
            "File failed PDF magic-byte verification.",
            error_code="INVALID_FILE_SIGNATURE",
            user_message="The uploaded file is not a valid PDF document.",
            corrective_action="Ensure the file is a genuine PDF (not a renamed file).",
        )

    try:
        reader = PdfReader(io.BytesIO(content), strict=False)
    except (PdfReadError, ValueError, OSError, KeyError) as exc:
        raise DocumentProcessingError(
            "PDF could not be parsed due to corruption or malformed structure.",
            error_code="CORRUPT_PDF",
            user_message="The uploaded PDF file appears corrupt or unreadable.",
            corrective_action="Re-export your resume as a fresh PDF and upload it again.",
            cause=exc,
        ) from exc

    if reader.is_encrypted:
        raise DocumentProcessingError(
            "Encrypted/password-protected PDF rejected.",
            error_code="ENCRYPTED_PDF",
            user_message="Password-protected PDF files are not supported.",
            corrective_action="Remove password protection from the PDF and upload it again.",
        )

    try:
        page_count = len(reader.pages)
    except (PdfReadError, ValueError, OSError, KeyError) as exc:
        raise DocumentProcessingError(
            "PDF page tree could not be read.",
            error_code="CORRUPT_PDF",
            user_message="The uploaded PDF file appears corrupt or unreadable.",
            corrective_action="Re-export your resume as a fresh PDF and upload it again.",
            cause=exc,
        ) from exc

    if page_count == 0:
        raise DocumentProcessingError(
            "PDF contains zero pages.",
            error_code="EMPTY_DOCUMENT",
            user_message="The uploaded PDF contains no pages.",
            corrective_action="Upload a PDF resume containing at least one text page.",
        )

    if page_count > max_pages:
        raise DocumentProcessingError(
            f"PDF page count {page_count} exceeds limit of {max_pages}.",
            error_code="PAGE_LIMIT_EXCEEDED",
            user_message=f"The PDF exceeds the maximum limit of {max_pages} pages.",
            corrective_action=f"Upload a resume with {max_pages} pages or fewer.",
        )

    page_texts: list[str] = []
    try:
        for page in reader.pages:
            page_texts.append(page.extract_text() or "")
    except (PdfReadError, ValueError, OSError, KeyError, NotImplementedError) as exc:
        raise DocumentProcessingError(
            "Failed while extracting text from PDF pages.",
            error_code="CORRUPT_PDF",
            user_message="Text could not be extracted from the uploaded PDF.",
            corrective_action="Re-export your resume as a standard text-based PDF and retry.",
            cause=exc,
        ) from exc

    cleaned_text = _clean_extracted_text("\n\n".join(page_texts))
    non_whitespace_count = sum(1 for ch in cleaned_text if not ch.isspace())
    if non_whitespace_count < min_text_chars:
        raise DocumentProcessingError(
            "PDF has near-zero extractable text; likely scanned or image-only.",
            error_code="SCANNED_PDF_UNSUPPORTED",
            user_message=(
                "This PDF appears to be scanned or image-only. "
                "OCR is not supported in this MVP version."
            ),
            corrective_action=(
                "Upload a text-based PDF or DOCX file exported directly from your editor."
            ),
        )

    if len(cleaned_text) > MAX_RESUME_TEXT_LEN:
        raise DocumentProcessingError(
            "Extracted PDF text exceeds maximum supported length.",
            error_code="DOCUMENT_TOO_LARGE",
            user_message="The extracted resume text exceeds the supported length limit.",
            corrective_action="Upload a concise resume within the configured limits.",
        )

    return ExtractedDocument(
        original_ext=".pdf",
        page_count=page_count,
        extracted_text=cleaned_text,
    )
