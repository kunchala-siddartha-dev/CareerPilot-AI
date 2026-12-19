"""Minimal Streamlit entry shell for CareerPilot AI (Segment 0 — Foundation)."""

from __future__ import annotations

import streamlit as st

from careerpilot.foundation import (
    configure_logging,
    ensure_runtime_dirs,
    get_logger,
    get_settings,
    operation_context,
    to_safe_error,
)


def main() -> None:
    """Initialize foundation services and render the Segment 0 status view."""
    st.set_page_config(page_title="CareerPilot AI", layout="centered")

    with operation_context() as op_id:
        try:
            settings = get_settings()
            ensure_runtime_dirs(settings)
            configure_logging(
                level=settings.log_level,
                log_to_file=settings.log_to_file,
                log_dir=settings.resolved_log_dir,
            )
            logger = get_logger("ui.shell")
            logger.info("Foundation initialized", extra={"app_env": settings.app_env})
        except Exception as exc:
            safe_err = to_safe_error(exc, operation_id=op_id)
            st.error(f"**{safe_err.error_code}** — {safe_err.user_message}")
            st.info(safe_err.corrective_action)
            st.caption(f"Operation ID: `{safe_err.operation_id}`")
            return

    st.title(settings.app_name)
    st.caption(f"Version {settings.app_version} · Environment: `{settings.app_env}`")
    st.success("Foundation layer (Segment 0) is initialized and ready.")
    st.info(
        "CareerPilot AI uses deterministic, rule-based analysis in the MVP. "
        "It never fabricates qualifications or predicts hiring outcomes."
    )


if __name__ == "__main__":
    main()
