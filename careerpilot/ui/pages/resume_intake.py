"""Page 2: Resume Upload (PDF/DOCX) and Extracted Text Inspector."""

from __future__ import annotations

import streamlit as st

from careerpilot.ui.components import render_safe_error
from careerpilot.ui.context import AppContext


def render(ctx: AppContext) -> None:
    """Render secure resume upload, inspection, and manual deletion view."""
    st.header("2. Resume Upload & Text Inspector")

    profiles = ctx.profile_service.list_profiles()
    if not profiles:
        st.warning("Create a candidate profile first on Page 1.")
        return

    labels = {p.candidate_id: f"{p.full_name} ({p.email})" for p in profiles}
    candidate_id = st.selectbox(
        "Candidate Profile",
        options=[p.candidate_id for p in profiles],
        format_func=lambda cid: labels[cid],
        key="resume_candidate_select",
    )

    uploaded = st.file_uploader(
        "Upload PDF or DOCX Resume",
        type=["pdf", "docx"],
        help=(
            f"Max size: {ctx.settings.max_upload_size_mb} MB · "
            f"Max pages: {ctx.settings.max_upload_pages}. "
            "Scanned/image-only PDFs are unsupported (no OCR in MVP)."
        ),
    )
    if uploaded is not None and st.button("Validate & Extract Resume"):
        try:
            saved = ctx.resume_service.upload_resume(
                candidate_id,
                filename=uploaded.name,
                content=uploaded.getvalue(),
            )
            st.success(
                f"Resume processed ({saved.original_ext}, {saved.page_count} page(s), "
                f"{saved.file_size_bytes:,} bytes). Original stored untouched."
            )
            st.rerun()
        except Exception as exc:
            render_safe_error(exc)

    resumes = ctx.resume_service.list_resumes(candidate_id)
    if not resumes:
        st.info("No resumes uploaded for this profile yet.")
        return

    st.subheader("Stored Resumes")
    for doc in resumes:
        title = (
            f"{doc.original_ext.upper()} · {doc.page_count} page(s) · "
            f"{doc.file_size_bytes:,} bytes · {doc.created_at[:19]}"
        )
        with st.expander(title):
            st.caption(f"Resume ID: `{doc.resume_id}` · Safe Ref: `{doc.safe_storage_ref}`")
            st.text_area(
                "Extracted Text (read-only)",
                value=doc.extracted_text,
                height=260,
                disabled=True,
                key=f"txt_{doc.resume_id}",
            )
            if st.button("Delete Resume & File", key=f"del_res_{doc.resume_id}"):
                try:
                    ctx.resume_service.delete_resume(doc.resume_id)
                    st.success("Resume record and stored file deleted.")
                    st.rerun()
                except Exception as exc:
                    render_safe_error(exc)
