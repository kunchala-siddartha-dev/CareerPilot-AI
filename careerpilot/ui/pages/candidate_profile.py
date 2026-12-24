"""Page 1: Candidate Profile and structured evidence CRUD."""

from __future__ import annotations

import streamlit as st

from careerpilot.domain import SkillSource
from careerpilot.ui.components import render_safe_error
from careerpilot.ui.context import AppContext


def render(ctx: AppContext) -> None:
    """Render candidate profile creation, editing, and evidence management."""
    st.header("1. Candidate Profile")

    with (
        st.expander("Create New Profile", expanded=not ctx.profile_service.list_profiles()),
        st.form("create_profile_form", clear_on_submit=True),
    ):
        full_name = st.text_input("Full Name*")
        email = st.text_input("Email*")
        phone = st.text_input("Phone (optional)")
        location = st.text_input("Location (optional)")
        submitted = st.form_submit_button("Create Profile")
        if submitted:
            try:
                created = ctx.profile_service.create_profile(
                    full_name=full_name,
                    email=email,
                    phone=phone or None,
                    location=location or None,
                )
                st.session_state["active_candidate_id"] = created.candidate_id
                st.success("Profile created.")
                st.rerun()
            except Exception as exc:
                render_safe_error(exc)

    profiles = ctx.profile_service.list_profiles()
    if not profiles:
        st.info("Create a candidate profile above to begin.")
        return

    labels = {p.candidate_id: f"{p.full_name} ({p.email})" for p in profiles}
    selected_id = st.selectbox(
        "Active Profile",
        options=[p.candidate_id for p in profiles],
        format_func=lambda cid: labels[cid],
    )
    st.session_state["active_candidate_id"] = selected_id
    full = ctx.profile_service.get_full_profile(selected_id)

    with st.expander("Edit Core Details"), st.form("edit_profile_form"):
        edit_name = st.text_input("Full Name*", value=full.profile.full_name)
        edit_email = st.text_input("Email*", value=full.profile.email)
        edit_phone = st.text_input("Phone (optional)", value=full.profile.phone or "")
        edit_location = st.text_input("Location (optional)", value=full.profile.location or "")
        if st.form_submit_button("Save Changes"):
            try:
                ctx.profile_service.update_profile(
                    selected_id,
                    full_name=edit_name,
                    email=edit_email,
                    phone=edit_phone or None,
                    location=edit_location or None,
                )
                st.success("Profile updated.")
                st.rerun()
            except Exception as exc:
                render_safe_error(exc)

    tab_skills, tab_exp, tab_proj, tab_edu = st.tabs(
        ["Skills", "Experience", "Projects", "Education"]
    )

    with tab_skills:
        with st.form("add_skill_form", clear_on_submit=True):
            skill_name = st.text_input("Skill Name*")
            proficiency = st.text_input("Proficiency (optional)")
            if st.form_submit_button("Add Skill"):
                try:
                    ctx.profile_service.add_skill(
                        selected_id,
                        canonical_skill=skill_name,
                        proficiency=proficiency or None,
                        source=SkillSource.PROFILE,
                    )
                    st.success("Skill added.")
                    st.rerun()
                except Exception as exc:
                    render_safe_error(exc)
        for sk in full.skills:
            cols = st.columns([4, 2, 1])
            cols[0].write(f"**{sk.canonical_skill}**")
            cols[1].caption(f"{sk.proficiency or 'unspecified'} · {sk.source.value}")
            if cols[2].button("Delete", key=f"del_sk_{sk.skill_id}"):
                ctx.profile_service.delete_skill(sk.skill_id)
                st.rerun()

    with tab_exp:
        with st.form("add_exp_form", clear_on_submit=True):
            employer = st.text_input("Employer*")
            title = st.text_input("Title*")
            start_date = st.text_input("Start Date (YYYY-MM or YYYY-MM-DD)*")
            end_date = st.text_input("End Date (optional)")
            responsibilities = st.text_area("Responsibilities")
            achievements = st.text_area("Achievements")
            if st.form_submit_button("Add Experience"):
                try:
                    ctx.profile_service.add_experience(
                        selected_id,
                        employer=employer,
                        title=title,
                        start_date=start_date,
                        end_date=end_date or None,
                        responsibilities=responsibilities,
                        achievements=achievements,
                    )
                    st.success("Experience added.")
                    st.rerun()
                except Exception as exc:
                    render_safe_error(exc)
        for exp in full.experience:
            date_range = f"{exp.start_date} - {exp.end_date or 'Present'}"
            with st.expander(f"{exp.title} — {exp.employer} ({date_range})"):
                if exp.responsibilities:
                    st.write(exp.responsibilities)
                if exp.achievements:
                    st.write(exp.achievements)
                if st.button("Delete Experience", key=f"del_exp_{exp.experience_id}"):
                    ctx.profile_service.delete_experience(exp.experience_id)
                    st.rerun()

    with tab_proj:
        with st.form("add_proj_form", clear_on_submit=True):
            proj_name = st.text_input("Project Name*")
            description = st.text_area("Description*")
            tech_csv = st.text_input("Technologies (comma-separated)")
            dates = st.text_input("Dates (optional)")
            evidence_notes = st.text_area("Evidence Notes (optional)")
            if st.form_submit_button("Add Project"):
                try:
                    technologies = [item.strip() for item in tech_csv.split(",") if item.strip()]
                    ctx.profile_service.add_project(
                        selected_id,
                        name=proj_name,
                        description=description,
                        technologies=technologies,
                        dates=dates or None,
                        evidence_notes=evidence_notes,
                    )
                    st.success("Project added.")
                    st.rerun()
                except Exception as exc:
                    render_safe_error(exc)
        for proj in full.projects:
            with st.expander(proj.name):
                st.write(proj.description)
                if proj.technologies:
                    st.caption("Technologies: " + ", ".join(proj.technologies))
                if st.button("Delete Project", key=f"del_proj_{proj.project_id}"):
                    ctx.profile_service.delete_project(proj.project_id)
                    st.rerun()

    with tab_edu:
        with st.form("add_edu_form", clear_on_submit=True):
            institution = st.text_input("Institution*")
            qualification = st.text_input("Qualification*")
            field = st.text_input("Field of Study*")
            edu_start = st.text_input("Start Date (YYYY-MM)*")
            edu_end = st.text_input("End Date (optional)")
            result = st.text_input("Result / GPA (optional)")
            if st.form_submit_button("Add Education"):
                try:
                    ctx.profile_service.add_education(
                        selected_id,
                        institution=institution,
                        qualification=qualification,
                        field=field,
                        start_date=edu_start,
                        end_date=edu_end or None,
                        result=result or None,
                    )
                    st.success("Education added.")
                    st.rerun()
                except Exception as exc:
                    render_safe_error(exc)
        for edu in full.education:
            with st.expander(f"{edu.qualification} in {edu.field} — {edu.institution}"):
                st.caption(f"{edu.start_date} - {edu.end_date or 'Present'} · {edu.result or ''}")
                if st.button("Delete Education", key=f"del_edu_{edu.education_id}"):
                    ctx.profile_service.delete_education(edu.education_id)
                    st.rerun()
