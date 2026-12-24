"""Page 5: Evidence-Linked Resume Improvement Review."""

from __future__ import annotations

import streamlit as st

from careerpilot.domain import SuggestionStatus
from careerpilot.ui.components import render_safe_error
from careerpilot.ui.context import AppContext


def render(ctx: AppContext) -> None:
    """Render suggestion generation and Accept / Edit / Reject review controls."""
    st.header("5. Resume Improvement Review")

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
        key="imp_candidate_select",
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
        "Resume",
        options=[r.resume_id for r in resumes],
        format_func=lambda rid: r_labels[rid],
        key="imp_resume_select",
    )
    j_labels = {j.job_id: f"{j.title or 'Untitled'} — {j.company or 'Unspecified'}" for j in jobs}
    job_id = st.selectbox(
        "Job Description",
        options=[j.job_id for j in jobs],
        format_func=lambda jid: j_labels[jid],
        key="imp_job_select",
    )

    if st.button("Generate Evidence-Linked Suggestions"):
        try:
            generated = ctx.improvement_service.generate_suggestions(
                candidate_id=candidate_id,
                resume_id=resume_id,
                job_id=job_id,
            )
            st.success(f"{len(generated)} suggestion(s) available for review.")
            st.rerun()
        except Exception as exc:
            render_safe_error(exc)

    suggestions = ctx.improvement_service.list_suggestions(job_id, resume_id)
    if not suggestions:
        st.info("No suggestions generated for this pair yet.")
        return

    for item in suggestions:
        title = (
            f"[{item.target_section}] status: {item.status.value} · ref: {item.source_evidence_ref}"
        )
        with st.expander(title, expanded=item.status is SuggestionStatus.PENDING):
            st.caption(item.rationale)
            if item.requires_metric_confirmation:
                st.warning(
                    "Contains `[insert verified metric]` — replace with a real metric "
                    "or remove before finalizing."
                )
            edited_text = st.text_area(
                "Proposed Wording",
                value=item.proposed_wording,
                key=f"wording_{item.suggestion_id}",
            )
            cols = st.columns(3)
            if cols[0].button("Accept", key=f"acc_{item.suggestion_id}"):
                ctx.improvement_service.accept_suggestion(item.suggestion_id)
                st.rerun()
            if cols[1].button("Save Edit & Approve", key=f"edit_{item.suggestion_id}"):
                try:
                    ctx.improvement_service.edit_suggestion(
                        item.suggestion_id,
                        proposed_wording=edited_text,
                    )
                    st.rerun()
                except Exception as exc:
                    render_safe_error(exc)
            if cols[2].button("Reject", key=f"rej_{item.suggestion_id}"):
                ctx.improvement_service.reject_suggestion(item.suggestion_id)
                st.rerun()
