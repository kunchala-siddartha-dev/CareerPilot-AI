"""Safe DOCX resume draft generation and export directory management."""

from __future__ import annotations

import re
import uuid
from pathlib import Path

from docx import Document

from careerpilot.domain.application_prep import ApplicationPackage
from careerpilot.foundation.exceptions import DocumentProcessingError, StorageError

_SAFE_EXPORT_REF_RE = re.compile(r"^[0-9a-f]{32}\.docx$")


def resolve_export_path(safe_export_ref: str, exports_dir: Path) -> Path:
    """Validate an export reference and guarantee containment strictly inside exports_dir."""
    if (
        not isinstance(safe_export_ref, str)
        or "\x00" in safe_export_ref
        or not _SAFE_EXPORT_REF_RE.match(safe_export_ref)
    ):
        raise DocumentProcessingError(
            "Rejected invalid or unsafe export reference.",
            error_code="INVALID_EXPORT_REF",
            user_message="The requested export file reference is invalid.",
        )

    resolved_root = exports_dir.resolve()
    target = (resolved_root / safe_export_ref).resolve()
    if not target.is_relative_to(resolved_root) or target.parent != resolved_root:
        raise DocumentProcessingError(
            "Resolved export path escaped the exports directory.",
            error_code="PATH_TRAVERSAL_BLOCKED",
            user_message="The requested export location is not permitted.",
        )
    return target


def export_application_docx(package: ApplicationPackage, exports_dir: Path) -> tuple[str, Path]:
    """Render an approved ApplicationPackage to a clean .docx file under exports_dir."""
    resolved_root = exports_dir.resolve()
    try:
        resolved_root.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise StorageError(
            "Failed to prepare exports directory.",
            error_code="STORAGE_INIT_ERROR",
            cause=exc,
        ) from exc

    doc = Document()
    profile = package.candidate_profile.profile

    # Header: candidate identity & contact line.
    doc.add_heading(profile.full_name, level=0)
    contact_parts = [part for part in (profile.email, profile.phone, profile.location) if part]
    if contact_parts:
        doc.add_paragraph(" | ".join(contact_parts))

    target_parts = [part for part in (package.job.title, package.job.company) if part]
    if target_parts:
        doc.add_paragraph(f"Target Role Draft: {' — '.join(target_parts)}")

    # Skills section.
    if package.candidate_profile.skills:
        doc.add_heading("Skills", level=1)
        skill_labels = [
            f"{sk.canonical_skill} ({sk.proficiency})" if sk.proficiency else sk.canonical_skill
            for sk in package.candidate_profile.skills
        ]
        doc.add_paragraph(", ".join(skill_labels))

    # Experience section.
    if package.candidate_profile.experience:
        doc.add_heading("Experience", level=1)
        for exp in package.candidate_profile.experience:
            date_range = f"{exp.start_date} - {exp.end_date or 'Present'}"
            doc.add_heading(f"{exp.title} — {exp.employer} ({date_range})", level=2)
            for block in (exp.responsibilities, exp.achievements):
                for line in block.splitlines():
                    cleaned = line.strip()
                    if cleaned:
                        doc.add_paragraph(cleaned, style="List Bullet")

    # Projects section.
    if package.candidate_profile.projects:
        doc.add_heading("Projects", level=1)
        for proj in package.candidate_profile.projects:
            heading_text = f"{proj.name} ({proj.dates})" if proj.dates else proj.name
            doc.add_heading(heading_text, level=2)
            doc.add_paragraph(proj.description)
            if proj.technologies:
                doc.add_paragraph(f"Technologies: {', '.join(proj.technologies)}")

    # Education section.
    if package.candidate_profile.education:
        doc.add_heading("Education", level=1)
        for edu in package.candidate_profile.education:
            date_range = f"{edu.start_date} - {edu.end_date or 'Present'}"
            summary = f"{edu.qualification} in {edu.field}, {edu.institution} ({date_range})"
            if edu.result:
                summary = f"{summary} — {edu.result}"
            doc.add_paragraph(summary, style="List Bullet")

    # Strictly approved role-tailored updates.
    if package.approved_suggestions:
        doc.add_heading("Approved Role-Tailored Updates", level=1)
        for suggestion in package.approved_suggestions:
            doc.add_paragraph(
                f"[{suggestion.target_section}] {suggestion.proposed_wording}",
                style="List Bullet",
            )

    safe_ref = f"{uuid.uuid4().hex}.docx"
    target = resolve_export_path(safe_ref, resolved_root)
    try:
        doc.save(str(target))
    except OSError as exc:
        raise StorageError(
            "Failed to save exported DOCX draft.",
            error_code="STORAGE_WRITE_ERROR",
            cause=exc,
        ) from exc
    return safe_ref, target


def read_export_bytes(safe_export_ref: str, exports_dir: Path) -> bytes:
    """Read raw bytes of an exported DOCX draft for UI download."""
    target = resolve_export_path(safe_export_ref, exports_dir)
    try:
        return target.read_bytes()
    except FileNotFoundError as exc:
        raise StorageError(
            "Exported DOCX file was not found on disk.",
            error_code="FILE_NOT_FOUND",
            cause=exc,
        ) from exc
    except OSError as exc:
        raise StorageError(
            "Failed to read exported DOCX file.",
            error_code="STORAGE_READ_ERROR",
            cause=exc,
        ) from exc


def delete_export_file(safe_export_ref: str, exports_dir: Path) -> bool:
    """Safely delete an exported DOCX draft inside exports_dir."""
    target = resolve_export_path(safe_export_ref, exports_dir)
    try:
        target.unlink(missing_ok=False)
        return True
    except FileNotFoundError:
        return False
    except OSError as exc:
        raise StorageError(
            "Failed to remove exported DOCX file.",
            error_code="STORAGE_DELETE_ERROR",
            cause=exc,
        ) from exc
