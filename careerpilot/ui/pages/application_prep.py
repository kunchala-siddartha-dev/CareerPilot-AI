"""Page 6: Application Preparation, Approved DOCX Export & Manual Checklist."""

from __future__ import annotations

import streamlit as st

from careerpilot.domain import SubmissionStatus
from careerpilot.ui.components import render_safe_error
from careerpilot.ui.context import AppContext


def render(ctx: AppContext) -> None:
    """Render approved-only DOCX draft export and candidate-led submission checklist."""
    st.header("6. Application Prep & DOCX Export")

    profiles = ctx.profile_service.list_profiles()
    jobs = ctx.jd_service.list_job_descriptions()
    if not profiles or not jobs:
        st.warning("Ensure at least one candidate profile and one job description exist.")
        return

    p_labels = {p.candidate_id: f"{p.full_name} ({p.email})" for p in profiles}
    candidate_id = st.selectbox(
        "Candidate Profile",
        options=[p.candidate_id for p in profiles],
        format_func=lambda cid: p_labels[cid],
        key="prep_candidate_select",
    )
    resumes = ctx.resume_service.list_resumes(candidate_id)
    if not resumes:
        st.warning("Upload a resume on Page 2 first.")
        return

    r_labels = {
        r.resume_id: f"{r.original_ext.upper()} · {r.page_count}p · {r.created_at[:19]}"
        for r in resumes
    }
    resume_id = st.selectbox(
        "Base Resume",
        options=[r.resume_id for r in resumes],
        format_func=lambda rid: r_labels[rid],
        key="prep_resume_select",
    )
    j_labels = {j.job_id: f"{j.title or 'Untitled'} — {j.company or 'Unspecified'}" for j in jobs}
    job_id = st.selectbox(
        "Target Job Description",
        options=[j.job_id for j in jobs],
        format_func=lambda jid: j_labels[jid],
        key="prep_job_select",
    )

    if st.button("Export Approved DOCX Draft"):
        try:
            draft, _ = ctx.prep_service.export_draft(
                candidate_id=candidate_id,
                resume_id=resume_id,
                job_id=job_id,
            )
            st.success(
                f"Exported DOCX draft with {len(draft.approved_suggestion_ids)} approved update(s)."
            )
            st.rerun()
        except Exception as exc:
            render_safe_error(exc)

    st.subheader("Official Pre-Submission Checklist (Candidate-Led)")
    for item in ctx.prep_service.get_submission_checklist():
        st.checkbox(f"**{item.label}** — {item.guidance}", key=f"chk_{item.item_id}")

    drafts = ctx.prep_service.list_drafts(candidate_id)
    if not drafts:
        st.info("No exported drafts yet.")
        return

    st.subheader("Exported Drafts")
    for draft in drafts:
        label = (
            f"Draft {draft.draft_id[:8]} · {draft.submission_status.value} · "
            f"{draft.created_at[:19]}"
        )
        with st.expander(label):
            st.caption(
                f"Approved suggestions: {len(draft.approved_suggestion_ids)} · "
                f"File ref: `{draft.safe_export_ref}`"
            )
            try:
                docx_bytes = ctx.prep_service.get_draft_bytes(draft.draft_id)
                st.download_button(
                    "Download DOCX",
                    data=docx_bytes,
                    file_name=f"careerpilot_draft_{draft.draft_id[:8]}.docx",
                    mime=(
                        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                    ),
                    key=f"dl_{draft.draft_id}",
                )
            except Exception as exc:
                render_safe_error(exc)

            cols = st.columns(2)
            if draft.submission_status is SubmissionStatus.DRAFT and cols[0].button(
                "Mark Submitted Manually",
                key=f"sub_{draft.draft_id}",
            ):
                ctx.prep_service.confirm_manual_submission(draft.draft_id)
                st.rerun()
            if cols[1].button("Delete Draft & File", key=f"del_dr_{draft.draft_id}"):
                ctx.prep_service.delete_draft(draft.draft_id)
                st.rerun()
