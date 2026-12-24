"""Shared Streamlit disclosure banners and safe error rendering helpers."""

from __future__ import annotations

from careerpilot.foundation import SafeError, to_safe_error


def build_disclosure_message(vocab_version: str) -> str:
    """Return the mandatory deterministic/non-ATS disclosure text."""
    return (
        f"**Rule-Based Deterministic Analysis · Vocabulary v{vocab_version}** — "
        "CareerPilot AI organizes documented candidate evidence using deterministic rules. "
        "Skill coverage is **not** an ATS score, shortlisting score, or hiring prediction. "
        "It never fabricates qualifications or submits applications automatically."
    )


def render_disclosures(vocab_version: str) -> None:
    """Render mandatory MVP transparency disclosures."""
    import streamlit as st

    st.info(build_disclosure_message(vocab_version))


def render_safe_error(exc: BaseException, *, operation_id: str | None = None) -> SafeError:
    """Convert any exception to SafeError and render without leaking stack traces."""
    import streamlit as st

    safe = to_safe_error(exc, operation_id=operation_id)
    st.error(f"**{safe.error_code}** — {safe.user_message}")
    st.caption(f"Next step: {safe.corrective_action}")
    st.caption(f"Operation ID: `{safe.operation_id}`")
    return safe
