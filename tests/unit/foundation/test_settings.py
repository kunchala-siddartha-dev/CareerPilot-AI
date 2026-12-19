"""Unit tests for centralized configuration loading and validation."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError as PydanticValidationError

from careerpilot.foundation import (
    ConfigurationError,
    Settings,
    clear_settings_cache,
    ensure_runtime_dirs,
    get_settings,
    load_settings,
    validate_startup,
)

REPO_ROOT = Path(__file__).resolve().parents[3]


@pytest.mark.unit
def test_defaults_load_without_env_file(tmp_path: Path) -> None:
    missing_env = tmp_path / "does-not-exist.env"
    settings = load_settings(use_env_file=True, env_file=missing_env)

    assert settings.app_env == "dev"
    assert settings.log_level == "INFO"
    assert settings.log_to_file is False
    assert settings.max_upload_size_mb == 5
    assert settings.max_upload_pages == 20
    assert settings.resolved_db_path == settings.data_dir / "careerpilot.db"
    assert settings.resolved_log_dir == settings.data_dir / "logs"
    assert settings.uploads_dir == settings.data_dir / "uploads"
    assert settings.exports_dir == settings.data_dir / "exports"


@pytest.mark.unit
def test_precedence_defaults_dotenv_env_overrides(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(
            [
                "APP_ENV=test",
                "LOG_LEVEL=warning",
                "MAX_UPLOAD_SIZE_MB=10",
                "MAX_UPLOAD_PAGES=30",
            ]
        ),
        encoding="utf-8",
    )

    # OS env overrides .env
    monkeypatch.setenv("LOG_LEVEL", "error")
    monkeypatch.setenv("MAX_UPLOAD_PAGES", "40")

    # Explicit overrides beat OS env and .env
    settings = load_settings(
        use_env_file=True,
        env_file=env_file,
        max_upload_pages=25,
        data_dir=tmp_path / "runtime",
    )

    assert settings.app_env == "test"
    assert settings.log_level == "ERROR"
    assert settings.max_upload_size_mb == 10
    assert settings.max_upload_pages == 25
    assert settings.data_dir == (tmp_path / "runtime").resolve()


@pytest.mark.unit
def test_use_env_file_false_ignores_dotenv(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("APP_ENV=prod\nLOG_LEVEL=CRITICAL\n", encoding="utf-8")

    settings = load_settings(use_env_file=False, env_file=env_file)
    assert settings.app_env == "dev"
    assert settings.log_level == "INFO"


@pytest.mark.unit
def test_settings_is_immutable() -> None:
    settings = load_settings(use_env_file=False)
    with pytest.raises(PydanticValidationError):
        settings.app_env = "prod"  # type: ignore[misc]


@pytest.mark.unit
@pytest.mark.parametrize(
    "overrides",
    [
        {"app_env": "staging"},
        {"app_env": 123},
        {"log_level": "VERBOSE"},
        {"log_level": 999},
        {"app_name": "   "},
        {"app_name": 123},
        {"app_version": ""},
        {"max_upload_size_mb": 0},
        {"max_upload_size_mb": 51},
        {"max_upload_pages": 0},
        {"max_upload_pages": 201},
        {"data_dir": "bad\x00path"},
        {"db_path": Path("bad\x00db.sqlite")},
    ],
)
def test_invalid_settings_raise_configuration_error(overrides: dict[str, object]) -> None:
    with pytest.raises(ConfigurationError) as exc_info:
        load_settings(use_env_file=False, **overrides)
    assert exc_info.value.error_code == "CONFIG_ERROR"


@pytest.mark.unit
def test_blank_optional_paths_fall_back_to_data_dir_defaults(tmp_path: Path) -> None:
    settings = load_settings(
        use_env_file=False,
        data_dir=tmp_path / "base",
        db_path="   ",
        log_dir="",
    )
    assert settings.resolved_db_path == settings.data_dir / "careerpilot.db"
    assert settings.resolved_log_dir == settings.data_dir / "logs"


@pytest.mark.unit
def test_dotenv_loaded_settings_is_plain_immutable_instance(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("APP_ENV=test\nUNKNOWN_FUTURE_KEY=ignored\n", encoding="utf-8")

    settings = load_settings(use_env_file=True, env_file=env_file)
    assert type(settings) is Settings
    assert settings.app_env == "test"
    with pytest.raises(PydanticValidationError):
        settings.log_level = "ERROR"  # type: ignore[misc]


@pytest.mark.security
def test_corrupt_non_utf8_dotenv_raises_configuration_error(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_bytes(b"\xff\xfeAPP_ENV=dev\n")

    with pytest.raises(ConfigurationError) as exc_info:
        load_settings(use_env_file=True, env_file=env_file)
    assert exc_info.value.error_code == "CONFIG_ERROR"


@pytest.mark.unit
def test_resolved_path_properties_guard_unpopulated_fields() -> None:
    unpopulated = Settings.model_construct(db_path=None, log_dir=None)
    with pytest.raises(ConfigurationError):
        _ = unpopulated.resolved_db_path
    with pytest.raises(ConfigurationError):
        _ = unpopulated.resolved_log_dir


@pytest.mark.unit
def test_ensure_runtime_dirs_wraps_os_error(tmp_path: Path) -> None:
    blocking_file = tmp_path / "not_a_dir"
    blocking_file.write_text("blocker", encoding="utf-8")
    settings = load_settings(use_env_file=False, data_dir=blocking_file)

    with pytest.raises(ConfigurationError) as exc_info:
        ensure_runtime_dirs(settings)
    assert exc_info.value.error_code == "CONFIG_ERROR"
    assert isinstance(exc_info.value.cause, OSError)


@pytest.mark.security
def test_streamlit_config_disables_stack_traces_and_telemetry() -> None:
    streamlit_cfg = (REPO_ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8")
    assert 'showErrorDetails = "none"' in streamlit_cfg
    assert "gatherUsageStats = false" in streamlit_cfg


@pytest.mark.security
def test_env_example_contains_no_real_secrets() -> None:
    content = (REPO_ROOT / ".env.example").read_text(encoding="utf-8")
    for line in content.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        key = stripped.split("=", 1)[0].upper()
        assert not any(bad in key for bad in ("PASSWORD", "SECRET", "TOKEN", "API_KEY"))


@pytest.mark.unit
def test_validate_startup_rejects_debug_in_prod() -> None:
    settings = load_settings(use_env_file=False, app_env="prod", log_level="DEBUG")
    with pytest.raises(ConfigurationError):
        validate_startup(settings)


@pytest.mark.unit
def test_validate_startup_allows_info_in_prod() -> None:
    settings = load_settings(use_env_file=False, app_env="prod", log_level="INFO")
    validated = validate_startup(settings)
    assert validated is settings


@pytest.mark.unit
def test_ensure_runtime_dirs_creates_expected_layout(tmp_path: Path) -> None:
    settings = load_settings(
        use_env_file=False,
        data_dir=tmp_path / "data",
        db_path=tmp_path / "custom_db" / "app.sqlite",
        log_dir=tmp_path / "custom_logs",
    )
    ensure_runtime_dirs(settings)

    assert settings.data_dir.is_dir()
    assert settings.uploads_dir.is_dir()
    assert settings.exports_dir.is_dir()
    assert settings.resolved_log_dir.is_dir()
    assert settings.resolved_db_path.parent.is_dir()


@pytest.mark.unit
def test_get_settings_caches_until_cleared(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "test")
    first = get_settings()
    assert isinstance(first, Settings)
    assert first.app_env == "test"

    monkeypatch.setenv("APP_ENV", "dev")
    assert get_settings().app_env == "test"

    clear_settings_cache()
    assert get_settings().app_env == "dev"


@pytest.mark.security
def test_repo_gitignore_protects_secrets_and_local_data() -> None:
    gitignore = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
    for pattern in (".env", "!.env.example", ".venv/", "data/", "logs/", "*.db"):
        assert pattern in gitignore
