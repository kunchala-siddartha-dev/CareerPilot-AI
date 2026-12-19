"""Shared pytest fixtures for CareerPilot AI tests."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from careerpilot.foundation.settings import clear_settings_cache

_FOUNDATION_ENV_KEYS = (
    "APP_ENV",
    "APP_NAME",
    "APP_VERSION",
    "DATA_DIR",
    "DB_PATH",
    "LOG_DIR",
    "LOG_LEVEL",
    "LOG_TO_FILE",
    "MAX_UPLOAD_SIZE_MB",
    "MAX_UPLOAD_PAGES",
)


@pytest.fixture(autouse=True)
def _clean_foundation_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Ensure every test runs isolated from ambient env vars and settings cache."""
    for key in _FOUNDATION_ENV_KEYS:
        monkeypatch.delenv(key, raising=False)
    clear_settings_cache()
    yield
    clear_settings_cache()
