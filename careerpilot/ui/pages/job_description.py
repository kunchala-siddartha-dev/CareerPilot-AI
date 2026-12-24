"""Page 3: Job Description Processing & Editable Requirement Review."""

from __future__ import annotations

import streamlit as st

from careerpilot.domain import ALLOWED_REQUIREMENT_CATEGORIES, ReviewState
from careerpilot.ui.components import render_safe_error
from careerpilot.ui.context import AppContext


def render(ctx: AppContext) -> None:
    """Render JD paste, deterministic extraction, and requirement review controls."""
    st.header("3. Job Description & Requirement Review")

    with (
        st.expander("Add Job Description", expanded=not ctx.jd_service.list_job_descriptions()),
        st.form("ingest_jd_form", clear_on_submit=True),
    ):
        title = st.text_input("Role Title (optional)")
        company = st.text_input("Company (optional)")
        raw_text = st.text_area(
            "Paste Job Description Text*",
            height=220,
            help="Treated strictly as untrusted inert data. No URLs are fetched.",
        )
        if st.form_submit_button("Analyze Job Description"):
            try:
                result = ctx.jd_service.ingest_job_description(
                    raw_text,
                    title=title or None,
                    company=company or None,
                )
                st.success(f"Extracted {len(result.requirements)} requirement(s) for review.")
                st.rerun()
            except Exception as exc:
                render_safe_error(exc)

    jobs = ctx.jd_service.list_job_descriptions()
    if not jobs:
        st.info("Paste a job description above to extract reviewable requirements.")
        return

    job_labels = {
        j.job_id: (
            f"{j.title or 'Untitled Role'} — {j.company or 'Unspecified'} ({j.created_at[:10]})"
        )
        for j in jobs
    }
    selected_job_id = st.selectbox(
        "Select Job Description",
        options=[j.job_id for j in jobs],
        format_func=lambda jid: job_labels[jid],
    )
    jd_data = ctx.jd_service.get_job_description(selected_job_id)

    st.subheader("Extracted Requirements")
    for req in jd_data.requirements:
        cols = st.columns([3, 2, 2, 1, 1])
        cols[0].write(f"**{req.canonical_skill_or_criterion}**")
        cols[1].caption(req.category)
        cols[2].caption(f"state: `{req.review_state.value}`")
        if req.review_state is not ReviewState.CONFIRMED and cols[3].button(
            "Confirm", key=f"cfm_{req.requirement_id}"
        ):
            ctx.jd_service.confirm_requirement(selected_job_id, req.requirement_id)
            st.rerun()
        if req.review_state is not ReviewState.REMOVED and cols[4].button(
            "Remove", key=f"rm_{req.requirement_id}"
        ):
            ctx.jd_service.remove_requirement(selected_job_id, req.requirement_id)
            st.rerun()

    with st.expander("Add Missed Requirement"), st.form("add_req_form", clear_on_submit=True):
        criterion = st.text_input("Skill or Criterion*")
        category = st.selectbox("Category", options=sorted(ALLOWED_REQUIREMENT_CATEGORIES))
        if st.form_submit_button("Add Requirement"):
            try:
                ctx.jd_service.add_requirement(
                    selected_job_id,
                    canonical_skill_or_criterion=criterion,
                    category=category,
                )
                st.success("Requirement added.")
                st.rerun()
            except Exception as exc:
                render_safe_error(exc)

    with st.expander("Normalized JD Text (read-only)"):
        st.text_area(
            "Normalized Text",
            value=jd_data.job.normalized_text,
            height=220,
            disabled=True,
        )
