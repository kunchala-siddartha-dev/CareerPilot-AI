"""Secure DOCX archive validation and plain-text extraction using python-docx."""

from __future__ import annotations

import io
import math
import re
import zipfile

from docx import Document
from docx.opc.exceptions import PackageNotFoundError

from careerpilot.domain.resume_models import MAX_RESUME_TEXT_LEN, ExtractedDocument
from careerpilot.foundation.exceptions import DocumentProcessingError

ZIP_MAGIC_PREFIXES: tuple[bytes, ...] = (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")
REQUIRED_DOCX_ENTRIES: frozenset[str] = frozenset({"[Content_Types].xml", "word/document.xml"})
MAX_ZIP_ENTRIES = 500
MAX_UNCOMPRESSED_BYTES = 50 * 1024 * 1024  # 50 MiB zip-bomb safety cap
MAX_COMPRESSION_RATIO = 100.0
ESTIMATED_WORDS_PER_PAGE = 450

_MULTI_SPACE_RE = re.compile(r"[ \t\f\v]+")
_NEWLINES_RE = re.compile(r"\r\n?|\n")
_MULTI_BLANK_LINES_RE = re.compile(r"\n{3,}")


def _clean_extracted_text(raw: str) -> str:
    normalized = _NEWLINES_RE.sub("\n", raw)
    lines = [_MULTI_SPACE_RE.sub(" ", line).strip() for line in normalized.split("\n")]
    return _MULTI_BLANK_LINES_RE.sub("\n\n", "\n".join(lines)).strip()


def _validate_docx_archive(content: bytes) -> None:
    if not content.startswith(ZIP_MAGIC_PREFIXES):
        raise DocumentProcessingError(
            "File failed DOCX ZIP magic-byte verification.",
            error_code="INVALID_FILE_SIGNATURE",
            user_message="The uploaded file is not a valid Word (.docx) document.",
            corrective_action="Ensure the file is a genuine .docx archive (not a renamed file).",
        )

    try:
        with zipfile.ZipFile(io.BytesIO(content), "r") as archive:
            infos = archive.infolist()
            if len(infos) > MAX_ZIP_ENTRIES:
                raise DocumentProcessingError(
                    f"DOCX archive contains too many entries ({len(infos)}).",
                    error_code="UNSAFE_ARCHIVE",
                    user_message="The uploaded DOCX archive structure is unsafe or invalid.",
                    corrective_action="Re-save your resume as a standard .docx file and retry.",
                )

            names = {info.filename for info in infos}
            if not REQUIRED_DOCX_ENTRIES.issubset(names):
                raise DocumentProcessingError(
                    "ZIP archive is missing required OOXML DOCX entries.",
                    error_code="INVALID_DOCX_STRUCTURE",
                    user_message="The uploaded file is not a valid Word (.docx) document.",
                    corrective_action=(
                        "Save the document in standard .docx format and upload again."
                    ),
                )

            for info in infos:
                if info.flag_bits & 0x1:
                    raise DocumentProcessingError(
                        "Encrypted DOCX archive rejected.",
                        error_code="ENCRYPTED_DOCX",
                        user_message="Password-protected Word documents are not supported.",
                        corrective_action="Remove password protection and upload the file again.",
                    )
                if "vbaproject.bin" in info.filename.lower():
                    raise DocumentProcessingError(
                        "Macro-enabled DOCX content rejected.",
                        error_code="MACROS_NOT_ALLOWED",
                        user_message="Documents containing macros are not permitted.",
                        corrective_action="Save the resume as a macro-free .docx file and retry.",
                    )

            total_uncompressed = sum(info.file_size for info in infos)
            compressed_total = max(sum(info.compress_size for info in infos), 1)
            if total_uncompressed > MAX_UNCOMPRESSED_BYTES or (
                total_uncompressed / compressed_total > MAX_COMPRESSION_RATIO
                and total_uncompressed > 1024 * 1024
            ):
                raise DocumentProcessingError(
                    "DOCX archive exceeded uncompressed expansion safety limits.",
                    error_code="UNSAFE_ARCHIVE",
                    user_message="The uploaded DOCX file exceeds safe expansion limits.",
                    corrective_action="Re-save your resume as a simple .docx file and retry.",
                )
    except (zipfile.BadZipFile, zipfile.LargeZipFile, OSError) as exc:
        raise DocumentProcessingError(
            "DOCX archive is corrupt or unreadable.",
            error_code="CORRUPT_DOCX",
            user_message="The uploaded Word (.docx) file appears corrupt or unreadable.",
            corrective_action="Re-save your resume as a fresh .docx file and upload it again.",
            cause=exc,
        ) from exc


def extract_docx_text(content: bytes, *, max_pages: int = 20) -> ExtractedDocument:
    """Validate and extract plain text (paragraphs and tables) from a DOCX byte payload."""
    if not content:
        raise DocumentProcessingError(
            "DOCX file content is empty.",
            error_code="EMPTY_FILE",
            user_message="The uploaded DOCX file is empty.",
            corrective_action="Select a valid, non-empty Word (.docx) resume and try again.",
        )

    _validate_docx_archive(content)

    try:
        doc = Document(io.BytesIO(content))
    except (PackageNotFoundError, ValueError, KeyError, OSError, zipfile.BadZipFile) as exc:
        raise DocumentProcessingError(
            "python-docx failed to parse document package.",
            error_code="CORRUPT_DOCX",
            user_message="The uploaded Word (.docx) file could not be read.",
            corrective_action="Re-save your resume as a standard .docx file and retry.",
            cause=exc,
        ) from exc

    blocks: list[str] = []
    for paragraph in doc.paragraphs:
        if paragraph.text and paragraph.text.strip():
            blocks.append(paragraph.text)

    for table in doc.tables:
        for row in table.rows:
            cell_texts = [
                cell.text.strip() for cell in row.cells if cell.text and cell.text.strip()
            ]
            if cell_texts:
                blocks.append(" | ".join(cell_texts))

    cleaned_text = _clean_extracted_text("\n".join(blocks))
    if not cleaned_text:
        raise DocumentProcessingError(
            "DOCX contains no extractable text.",
            error_code="EMPTY_DOCUMENT",
            user_message="The uploaded Word document contains no readable text.",
            corrective_action="Upload a .docx resume containing readable text content.",
        )

    if len(cleaned_text) > MAX_RESUME_TEXT_LEN:
        raise DocumentProcessingError(
            "Extracted DOCX text exceeds maximum supported length.",
            error_code="DOCUMENT_TOO_LARGE",
            user_message="The extracted resume text exceeds the supported length limit.",
            corrective_action="Upload a concise resume within the configured limits.",
        )

    # DOCX has no authoritative rendered page count without a layout engine;
    # estimate conservatively from explicit breaks + word count.
    explicit_breaks = 0
    for paragraph in doc.paragraphs:
        if "w:br" in paragraph._p.xml and 'w:type="page"' in paragraph._p.xml:
            explicit_breaks += 1
    word_count = len(cleaned_text.split())
    estimated_pages = max(1, explicit_breaks + 1, math.ceil(word_count / ESTIMATED_WORDS_PER_PAGE))

    if estimated_pages > max_pages:
        raise DocumentProcessingError(
            f"DOCX estimated page count {estimated_pages} exceeds limit of {max_pages}.",
            error_code="PAGE_LIMIT_EXCEEDED",
            user_message=f"The DOCX document exceeds the maximum limit of {max_pages} pages.",
            corrective_action=f"Upload a resume with {max_pages} pages or fewer.",
        )

    return ExtractedDocument(
        original_ext=".docx",
        page_count=estimated_pages,
        extracted_text=cleaned_text,
    )
