"""Page 4: Deterministic Resume-to-Job Match & Three-Tier Skill-Gap Analysis."""

from __future__ import annotations

import streamlit as st

from careerpilot.domain import CoverageStatus
from careerpilot.ui.components import render_safe_error
from careerpilot.ui.context import AppContext


def render(ctx: AppContext) -> None:
    """Render deterministic skill coverage and three-tier skill-gap breakdown."""
    st.header("4. Match & Skill-Gap Analysis")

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
        key="match_candidate_select",
    )

    resumes = ctx.resume_service.list_resumes(candidate_id)
    if not resumes:
        st.warning("Upload a resume for this candidate on Page 2 first.")
        return

    r_labels = {
        r.resume_id: f"{r.original_ext.upper()} · {r.page_count}p · {r.created_at[:19]}"
        for r in resumes
    }
    resume_id = st.selectbox(
        "Resume",
        options=[r.resume_id for r in resumes],
        format_func=lambda rid: r_labels[rid],
        key="match_resume_select",
    )

    j_labels = {j.job_id: f"{j.title or 'Untitled'} — {j.company or 'Unspecified'}" for j in jobs}
    job_id = st.selectbox(
        "Job Description",
        options=[j.job_id for j in jobs],
        format_func=lambda jid: j_labels[jid],
        key="match_job_select",
    )

    if not st.button("Run Deterministic Match & Gap Analysis"):
        return

    try:
        match_report = ctx.match_service.match_candidate_to_job(
            candidate_id=candidate_id,
            resume_id=resume_id,
            job_id=job_id,
        )
        gap_report = ctx.gap_analyzer.analyze(match_report)
    except Exception as exc:
        render_safe_error(exc)
        return

    st.caption(match_report.methodology_note)
    cols = st.columns(4)
    coverage_display = (
        f"{match_report.skill_coverage_pct:.1f}%"
        if match_report.coverage_status is CoverageStatus.CALCULATED
        and match_report.skill_coverage_pct is not None
        else "not_calculable"
    )
    cols[0].metric("Skill Coverage (non-ATS)", coverage_display)
    cols[1].metric("Matched", match_report.matched_count)
    cols[2].metric("Partially Matched", match_report.partial_count)
    cols[3].metric("Missing Evidence", match_report.missing_count)

    st.info(gap_report.fairness_notice)

    st.subheader("Matched Evidence")
    if not gap_report.matched:
        st.caption("No direct resume matches found.")
    for item in gap_report.matched:
        st.success(f"**{item.criterion}** ({item.category}) — {item.explanation}")

    st.subheader("Partially Matched (Profile-Only Evidence)")
    if not gap_report.partially_matched:
        st.caption("No profile-only partial matches found.")
    for item in gap_report.partially_matched:
        st.warning(
            f"**{item.criterion}** ({item.category}) — {item.explanation}\n\n"
            f"*{item.clarification_prompt}*"
        )

    st.subheader("Missing Evidence (Not Currently Evidenced)")
    if not gap_report.missing_evidence:
        st.caption("No missing-evidence skill requirements.")
    for item in gap_report.missing_evidence:
        st.write(
            f"- **{item.criterion}** ({item.category}): {item.explanation} "
            f"*{item.clarification_prompt}*"
        )

    if gap_report.manual_review_criteria:
        st.subheader("Non-Skill Criteria for Manual Review")
        for criterion in gap_report.manual_review_criteria:
            st.write(f"- {criterion}")
