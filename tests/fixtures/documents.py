"""Pure-Python synthetic PDF and DOCX builders for deterministic testing."""

from __future__ import annotations

import io
import zipfile

from docx import Document
from pypdf import PdfReader, PdfWriter


def _escape_pdf_text(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def build_text_pdf(pages: list[str]) -> bytes:
    """Build a valid multi-page text-based PDF in memory with accurate xref offsets."""
    objects: list[bytes] = []

    def add_obj(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    catalog_id = add_obj(b"")  # placeholder 1
    pages_id = add_obj(b"")  # placeholder 2
    font_id = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")

    page_ids: list[int] = []
    for page_text in pages:
        stream_lines = [b"BT", b"/F1 12 Tf", b"50 750 Td", b"16 TL"]
        for line in page_text.splitlines() or [""]:
            escaped = _escape_pdf_text(line).encode("latin-1", errors="replace")
            stream_lines.append(b"(" + escaped + b") Tj T*")
        stream_lines.append(b"ET")
        stream_data = b"\n".join(stream_lines)

        content_obj = (
            f"<< /Length {len(stream_data)} >>\nstream\n".encode("ascii")
            + stream_data
            + b"\nendstream"
        )
        content_id = add_obj(content_obj)
        page_obj = (
            f"<< /Type /Page /Parent {pages_id} 0 R "
            f"/MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 {font_id} 0 R >> >> "
            f"/Contents {content_id} 0 R >>"
        ).encode("ascii")
        page_ids.append(add_obj(page_obj))

    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects[catalog_id - 1] = f"<< /Type /Catalog /Pages {pages_id} 0 R >>".encode("ascii")
    objects[pages_id - 1] = f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode(
        "ascii"
    )

    buffer = io.BytesIO()
    buffer.write(b"%PDF-1.4\n")
    offsets: list[int] = [0]
    for idx, body in enumerate(objects, start=1):
        offsets.append(buffer.tell())
        buffer.write(f"{idx} 0 obj\n".encode("ascii"))
        buffer.write(body)
        buffer.write(b"\nendobj\n")

    xref_pos = buffer.tell()
    buffer.write(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    buffer.write(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        buffer.write(f"{offset:010d} 00000 n \n".encode("ascii"))
    buffer.write(
        f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_id} 0 R >>\n"
        f"startxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    return buffer.getvalue()


def build_blank_pdf(page_count: int = 1) -> bytes:
    """Build a valid PDF with blank pages simulating a scanned/image-only document."""
    writer = PdfWriter()
    for _ in range(page_count):
        writer.add_blank_page(width=612, height=792)
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


def build_encrypted_pdf(text: str, password: str = "secret") -> bytes:  # noqa: S107
    """Build a password-protected PDF wrapping synthetic text content."""
    base_pdf = build_text_pdf([text])
    reader = PdfReader(io.BytesIO(base_pdf))
    writer = PdfWriter()
    for page in reader.pages:
        writer.add_page(page)
    writer.encrypt(password)
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


def build_docx(
    paragraphs: list[str],
    tables: list[list[list[str]]] | None = None,
    *,
    with_macro: bool = False,
) -> bytes:
    """Build a valid DOCX archive in memory using python-docx."""
    doc = Document()
    for para in paragraphs:
        doc.add_paragraph(para)
    if tables:
        for table_rows in tables:
            cols = max(len(r) for r in table_rows)
            table = doc.add_table(rows=len(table_rows), cols=cols)
            for r_idx, row in enumerate(table_rows):
                for c_idx, cell_text in enumerate(row):
                    table.rows[r_idx].cells[c_idx].text = cell_text

    buffer = io.BytesIO()
    doc.save(buffer)
    raw_bytes = buffer.getvalue()

    if not with_macro:
        return raw_bytes

    macro_buffer = io.BytesIO()
    with (
        zipfile.ZipFile(io.BytesIO(raw_bytes), "r") as src,
        zipfile.ZipFile(macro_buffer, "w") as dst,
    ):
        for item in src.infolist():
            dst.writestr(item, src.read(item.filename))
        dst.writestr("word/vbaProject.bin", b"dummy-macro-payload")
    return macro_buffer.getvalue()


def build_zip_with_entries(entries: dict[str, bytes]) -> bytes:
    """Build a synthetic ZIP archive containing caller-specified entries."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    return buffer.getvalue()
