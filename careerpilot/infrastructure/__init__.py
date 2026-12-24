"""Public interface for CareerPilot AI document processing and safe local storage."""

from careerpilot.infrastructure.docx_extractor import (
    MAX_COMPRESSION_RATIO,
    MAX_UNCOMPRESSED_BYTES,
    MAX_ZIP_ENTRIES,
    REQUIRED_DOCX_ENTRIES,
    ZIP_MAGIC_PREFIXES,
    extract_docx_text,
)
from careerpilot.infrastructure.file_store import LocalFileStore, extract_safe_extension
from careerpilot.infrastructure.pdf_extractor import (
    DEFAULT_MIN_SCANNED_CHARS,
    PDF_MAGIC_PREFIX,
    extract_pdf_text,
)

__all__ = [
    "DEFAULT_MIN_SCANNED_CHARS",
    "MAX_COMPRESSION_RATIO",
    "MAX_UNCOMPRESSED_BYTES",
    "MAX_ZIP_ENTRIES",
    "PDF_MAGIC_PREFIX",
    "REQUIRED_DOCX_ENTRIES",
    "ZIP_MAGIC_PREFIXES",
    "LocalFileStore",
    "extract_docx_text",
    "extract_pdf_text",
    "extract_safe_extension",
]
