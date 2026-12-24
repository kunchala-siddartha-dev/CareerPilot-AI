"""Multipage Streamlit entry point for CareerPilot AI (MVP v1.0)."""

from __future__ import annotations

import streamlit as st

from careerpilot.foundation import (
    configure_logging,
    get_logger,
    get_settings,
    operation_context,
    validate_startup,
)
from careerpilot.ui.components import render_disclosures, render_safe_error
from careerpilot.ui.context import build_app_context
from careerpilot.ui.pages import (
    application_prep,
    candidate_profile,
    data_management,
    improvements,
    job_description,
    match_gap,
    resume_intake,
)

PAGES = {
    "1. Candidate Profile": candidate_profile.render,
    "2. Resume Upload & Inspector": resume_intake.render,
    "3. Job Description & Review": job_description.render,
    "4. Match & Skill-Gap Analysis": match_gap.render,
    "5. Resume Improvement Review": improvements.render,
    "6. Application Prep & DOCX Export": application_prep.render,
    "7. Data Management": data_management.render,
}


def main() -> None:
    """Initialize application context, render mandatory disclosures, and route pages."""
    st.set_page_config(page_title="CareerPilot AI", layout="wide")

    with operation_context() as op_id:
        try:
            settings = get_settings()
            validate_startup(settings)
            configure_logging(
                level=settings.log_level,
                log_to_file=settings.log_to_file,
                log_dir=settings.resolved_log_dir,
            )
            ctx = build_app_context(settings)
            logger = get_logger("ui.app")
            logger.info("CareerPilot AI UI ready", extra={"app_env": settings.app_env})
        except Exception as exc:
            render_safe_error(exc, operation_id=op_id)
            return

    st.sidebar.title(settings.app_name)
    st.sidebar.caption(
        f"v{settings.app_version} · Vocab v{ctx.vocab_version} · env: `{settings.app_env}`"
    )
    selected_page = st.sidebar.radio("Navigation", options=list(PAGES))

    render_disclosures(ctx.vocab_version)

    try:
        PAGES[selected_page](ctx)
    except Exception as exc:
        render_safe_error(exc)


if __name__ == "__main__":
    main()
