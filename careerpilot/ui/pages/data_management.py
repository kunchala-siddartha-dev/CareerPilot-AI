"""Page 7: Local Data Management & Manual Delete-Anytime Controls."""

from __future__ import annotations

import streamlit as st

from careerpilot.ui.components import render_safe_error
from careerpilot.ui.context import AppContext


def render(ctx: AppContext) -> None:
    """Render manual per-entity deletion and full local wipe controls."""
    st.header("7. Data Management")
    st.caption(f"Local DATA_DIR: `{ctx.settings.data_dir}`")

    profiles = ctx.profile_service.list_profiles()
    jobs = ctx.jd_service.list_job_descriptions()

    st.subheader("Delete Job Descriptions")
    if not jobs:
        st.caption("No stored job descriptions.")
    for jd in jobs:
        cols = st.columns([4, 1])
        cols[0].write(f"{jd.title or 'Untitled'} — {jd.company or 'Unspecified'}")
        if cols[1].button("Delete JD", key=f"dm_del_jd_{jd.job_id}"):
            try:
                ctx.jd_service.delete_job_description(jd.job_id)
                st.rerun()
            except Exception as exc:
                render_safe_error(exc)

    st.subheader("Delete Individual Profiles (including stored resumes & drafts)")
    if not profiles:
        st.caption("No stored candidate profiles.")
    for profile in profiles:
        cols = st.columns([4, 1])
        cols[0].write(f"{profile.full_name} ({profile.email})")
        if cols[1].button("Delete Profile", key=f"dm_del_p_{profile.candidate_id}"):
            try:
                for draft in ctx.prep_service.list_drafts(profile.candidate_id):
                    ctx.prep_service.delete_draft(draft.draft_id)
                for resume in ctx.resume_service.list_resumes(profile.candidate_id):
                    ctx.resume_service.delete_resume(resume.resume_id)
                ctx.profile_service.delete_profile(profile.candidate_id)
                st.success("Profile and associated files deleted.")
                st.rerun()
            except Exception as exc:
                render_safe_error(exc)

    st.divider()
    st.subheader("Full Manual Wipe")
    confirm = st.checkbox(
        "I understand this permanently deletes all local profiles, uploaded resumes, "
        "exported drafts, and job descriptions.",
        key="confirm_full_wipe",
    )
    if st.button("Wipe All Local Data", disabled=not confirm):
        try:
            for profile in ctx.profile_service.list_profiles():
                for draft in ctx.prep_service.list_drafts(profile.candidate_id):
                    ctx.prep_service.delete_draft(draft.draft_id)
                for resume in ctx.resume_service.list_resumes(profile.candidate_id):
                    ctx.resume_service.delete_resume(resume.resume_id)
            for jd in ctx.jd_service.list_job_descriptions():
                ctx.jd_service.delete_job_description(jd.job_id)
            ctx.profile_service.wipe_all_profiles()
            st.success("All local CareerPilot AI data removed.")
            st.rerun()
        except Exception as exc:
            render_safe_error(exc)
