"""Centralized, validated environment configuration for CareerPilot AI."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from pydantic import (
    Field,
    field_validator,
    model_validator,
)
from pydantic import ValidationError as PydanticValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

from careerpilot.foundation.exceptions import ConfigurationError

AppEnv = Literal["dev", "test", "prod"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]


class Settings(BaseSettings):
    """Immutable application settings.

    Precedence (lowest to highest):
    1. Model defaults
    2. Optional .env file (when explicitly provided via load_settings)
    3. OS environment variables
    4. Explicit keyword overrides
    """

    model_config = SettingsConfigDict(
        env_file=None,
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        frozen=True,
    )

    app_env: AppEnv = "dev"
    app_name: str = "CareerPilot AI"
    app_version: str = "0.1.0"

    data_dir: Path = Field(default_factory=lambda: Path("data"))
    db_path: Path | None = None
    log_dir: Path | None = None

    log_level: LogLevel = "INFO"
    log_to_file: bool = False

    max_upload_size_mb: int = Field(default=5, ge=1, le=50)
    max_upload_pages: int = Field(default=20, ge=1, le=200)

    @field_validator("app_name", "app_version", mode="before")
    @classmethod
    def _reject_blank_metadata(cls, value: Any) -> Any:
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                raise ValueError("Value must not be empty or whitespace.")
            return stripped
        return value

    @field_validator("app_env", mode="before")
    @classmethod
    def _normalize_app_env(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator("log_level", mode="before")
    @classmethod
    def _normalize_log_level(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip().upper()
        return value

    @field_validator("data_dir", "db_path", "log_dir", mode="before")
    @classmethod
    def _coerce_optional_path(cls, value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, str):
            if "\x00" in value:
                raise ValueError("Path must not contain NUL bytes.")
            if not value.strip():
                return None
            return value
        if isinstance(value, Path) and "\x00" in str(value):
            raise ValueError("Path must not contain NUL bytes.")
        return value

    @model_validator(mode="after")
    def _resolve_paths(self) -> Settings:
        resolved_data_dir = self.data_dir.expanduser().resolve()
        resolved_db_path = (
            self.db_path.expanduser().resolve()
            if self.db_path is not None
            else (resolved_data_dir / "careerpilot.db")
        )
        resolved_log_dir = (
            self.log_dir.expanduser().resolve()
            if self.log_dir is not None
            else (resolved_data_dir / "logs")
        )
        object.__setattr__(self, "data_dir", resolved_data_dir)
        object.__setattr__(self, "db_path", resolved_db_path)
        object.__setattr__(self, "log_dir", resolved_log_dir)
        return self

    @property
    def uploads_dir(self) -> Path:
        """Directory holding safely renamed uploaded resume files."""
        return self.data_dir / "uploads"

    @property
    def exports_dir(self) -> Path:
        """Directory holding generated application DOCX exports."""
        return self.data_dir / "exports"

    @property
    def resolved_db_path(self) -> Path:
        """Non-optional SQLite database path (guaranteed populated after validation)."""
        if self.db_path is None:
            raise ConfigurationError("Database path is not resolved.")
        return self.db_path

    @property
    def resolved_log_dir(self) -> Path:
        """Non-optional log directory path (guaranteed populated after validation)."""
        if self.log_dir is None:
            raise ConfigurationError("Log directory path is not resolved.")
        return self.log_dir


def _build_env_file_settings_class(env_file: Path) -> type[Settings]:
    class _EnvFileSettings(Settings):
        model_config = SettingsConfigDict(
            env_file=env_file,
            env_file_encoding="utf-8",
            case_sensitive=False,
            extra="ignore",
            frozen=True,
        )

    return _EnvFileSettings


def load_settings(
    *,
    use_env_file: bool = True,
    env_file: Path | str | None = ".env",
    **overrides: Any,
) -> Settings:
    """Load and validate application settings with strict precedence.

    Parameters
    ----------
    use_env_file:
        When False, skips reading any .env file (recommended for unit tests).
    env_file:
        Path to the optional .env file when use_env_file is True.
    **overrides:
        Explicit keyword overrides with the highest precedence.
    """
    settings_cls: type[Settings] = Settings
    if use_env_file and env_file is not None:
        candidate = Path(env_file)
        if candidate.is_file():
            settings_cls = _build_env_file_settings_class(candidate)

    try:
        loaded = settings_cls(**overrides)
    except PydanticValidationError as exc:
        invalid_fields = sorted(
            {".".join(str(part) for part in err.get("loc", ())) for err in exc.errors()}
        )
        field_summary = ", ".join(invalid_fields) if invalid_fields else "unknown"
        raise ConfigurationError(
            f"Invalid configuration fields: {field_summary}",
            cause=exc,
        ) from exc
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise ConfigurationError(
            "Failed to read or parse configuration source.",
            cause=exc,
        ) from exc

    # Ensure callers always receive a plain Settings instance (not dynamic subclass).
    if type(loaded) is not Settings:
        return Settings.model_construct(**loaded.model_dump())
    return loaded


def validate_startup(settings: Settings) -> Settings:
    """Validate cross-field startup invariants before the application serves work."""
    if settings.app_env == "prod" and settings.log_level == "DEBUG":
        raise ConfigurationError(
            "LOG_LEVEL=DEBUG is disallowed when APP_ENV=prod.",
            corrective_action="Set LOG_LEVEL to INFO, WARNING, ERROR, or CRITICAL in production.",
        )

    return settings


def ensure_runtime_dirs(settings: Settings) -> None:
    """Create local runtime directories required by storage, uploads, exports, and logs."""
    required_dirs = (
        settings.data_dir,
        settings.uploads_dir,
        settings.exports_dir,
        settings.resolved_log_dir,
        settings.resolved_db_path.parent,
    )
    try:
        for directory in required_dirs:
            directory.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise ConfigurationError(
            "Failed to create required runtime directories.",
            user_message="Local application folders could not be created.",
            corrective_action=(
                "Check write permissions for DATA_DIR, DB_PATH, and LOG_DIR, then restart."
            ),
            cause=exc,
        ) from exc


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached process-wide settings loaded using standard precedence."""
    return validate_startup(load_settings())


def clear_settings_cache() -> None:
    """Clear cached settings (primarily for automated tests)."""
    get_settings.cache_clear()
