"""Safe local file storage enforcing UUID filenames and strict directory containment."""

from __future__ import annotations

import re
import uuid
from pathlib import Path

from careerpilot.domain.resume_models import ALLOWED_RESUME_EXTENSIONS
from careerpilot.foundation.exceptions import DocumentProcessingError, StorageError

_SAFE_REF_RE = re.compile(r"^[0-9a-f]{32}\.(pdf|docx)$")


def extract_safe_extension(filename: str) -> str:
    """Extract and validate only the file extension, ignoring all path components."""
    if not isinstance(filename, str) or "\x00" in filename or not filename.strip():
        raise DocumentProcessingError(
            "Invalid upload filename.",
            error_code="INVALID_FILENAME",
            user_message="The uploaded filename is invalid.",
            corrective_action="Rename the file to a standard .pdf or .docx filename and retry.",
        )

    # Normalize Windows and POSIX separators before inspecting basename only.
    basename = filename.replace("\\", "/").rsplit("/", 1)[-1].strip()
    if not basename or basename in {".", ".."}:
        raise DocumentProcessingError(
            "Upload filename has no valid basename.",
            error_code="INVALID_FILENAME",
            user_message="The uploaded filename is invalid.",
            corrective_action="Upload a valid .pdf or .docx file.",
        )

    dot_index = basename.rfind(".")
    if dot_index <= 0 or dot_index == len(basename) - 1:
        raise DocumentProcessingError(
            "Upload filename is missing a supported extension.",
            error_code="UNSUPPORTED_FILE_TYPE",
            user_message="Only PDF (.pdf) and Word (.docx) files are supported.",
            corrective_action="Upload a resume saved in .pdf or .docx format.",
        )

    ext = basename[dot_index:].lower()
    if ext not in ALLOWED_RESUME_EXTENSIONS:
        raise DocumentProcessingError(
            f"Unsupported upload extension: {ext!r}.",
            error_code="UNSUPPORTED_FILE_TYPE",
            user_message="Only PDF (.pdf) and Word (.docx) files are supported.",
            corrective_action="Convert your resume to .pdf or .docx and upload it again.",
        )
    return ext


class LocalFileStore:
    """Stores immutable uploaded files inside an isolated local directory."""

    def __init__(self, base_dir: Path) -> None:
        self._base_dir = base_dir.resolve()

    @property
    def base_dir(self) -> Path:
        """Return the resolved root directory containing stored uploads."""
        return self._base_dir

    def _ensure_dir(self) -> None:
        try:
            self._base_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise StorageError(
                "Failed to prepare upload storage directory.",
                error_code="STORAGE_INIT_ERROR",
                cause=exc,
            ) from exc

    def resolve_path(self, safe_storage_ref: str) -> Path:
        """Validate a generated storage reference and guarantee containment inside base_dir."""
        if (
            not isinstance(safe_storage_ref, str)
            or "\x00" in safe_storage_ref
            or not _SAFE_REF_RE.match(safe_storage_ref)
        ):
            raise DocumentProcessingError(
                "Rejected invalid or unsafe storage reference.",
                error_code="INVALID_STORAGE_REF",
                user_message="The requested file reference is invalid.",
                corrective_action="Select a valid uploaded resume from the application.",
            )

        candidate = (self._base_dir / safe_storage_ref).resolve()
        if not candidate.is_relative_to(self._base_dir) or candidate.parent != self._base_dir:
            raise DocumentProcessingError(
                "Resolved storage path escaped the upload directory.",
                error_code="PATH_TRAVERSAL_BLOCKED",
                user_message="The requested file location is not permitted.",
                corrective_action="Select a valid uploaded resume from the application.",
            )
        return candidate

    def save_bytes(self, content: bytes, *, extension: str) -> str:
        """Save raw file bytes under a new UUID filename without overwriting existing files."""
        ext = extension.strip().lower()
        if ext not in ALLOWED_RESUME_EXTENSIONS:
            raise DocumentProcessingError(
                f"Unsupported storage extension: {ext!r}.",
                error_code="UNSUPPORTED_FILE_TYPE",
                user_message="Only PDF (.pdf) and Word (.docx) files are supported.",
            )
        if not content:
            raise DocumentProcessingError(
                "Attempted to store empty file content.",
                error_code="EMPTY_FILE",
                user_message="The uploaded file is empty.",
                corrective_action="Select a non-empty PDF or DOCX file and try again.",
            )

        self._ensure_dir()
        safe_ref = f"{uuid.uuid4().hex}{ext}"
        target = self.resolve_path(safe_ref)
        try:
            with target.open("xb") as handle:
                handle.write(content)
        except OSError as exc:
            raise StorageError(
                "Failed to write uploaded file to local storage.",
                error_code="STORAGE_WRITE_ERROR",
                cause=exc,
            ) from exc
        return safe_ref

    def read_bytes(self, safe_storage_ref: str) -> bytes:
        """Read stored raw bytes for a validated storage reference."""
        target = self.resolve_path(safe_storage_ref)
        try:
            return target.read_bytes()
        except FileNotFoundError as exc:
            raise StorageError(
                "Stored resume file was not found on disk.",
                error_code="FILE_NOT_FOUND",
                cause=exc,
            ) from exc
        except OSError as exc:
            raise StorageError(
                "Failed to read stored resume file.",
                error_code="STORAGE_READ_ERROR",
                cause=exc,
            ) from exc

    def delete_file(self, safe_storage_ref: str) -> bool:
        """Delete a stored file safely. Returns True if a file existed and was removed."""
        target = self.resolve_path(safe_storage_ref)
        try:
            target.unlink(missing_ok=False)
            return True
        except FileNotFoundError:
            return False
        except OSError as exc:
            raise StorageError(
                "Failed to remove stored resume file.",
                error_code="STORAGE_DELETE_ERROR",
                cause=exc,
            ) from exc

    def exists(self, safe_storage_ref: str) -> bool:
        """Check whether a validated storage reference exists on disk."""
        return self.resolve_path(safe_storage_ref).is_file()
