"""Application settings.

The settings object exposes raw values as attributes for runtime use, but its
repr and serialization paths intentionally hide credentials and allowlists.
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any
from urllib.parse import urlparse

from pydantic import Field, SecretStr, ValidationError, field_serializer, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from qbit_telegram_controller.observability import redact_sensitive


class ConfigError(RuntimeError):
    """Raised when application configuration cannot be safely loaded."""


class AppSettings(BaseSettings):
    """Validated environment-backed application settings."""

    telegram_bot_token: SecretStr = Field(
        ...,
        validation_alias="TELEGRAM_BOT_TOKEN",
        repr=False,
    )
    telegram_allowed_user_ids: Annotated[tuple[int, ...], NoDecode] = Field(
        ...,
        validation_alias="TELEGRAM_ALLOWED_USER_IDS",
        repr=False,
    )
    qbittorrent_url: str = Field(..., validation_alias="QBITTORRENT_URL", repr=False)
    qbittorrent_username: SecretStr = Field(
        ...,
        validation_alias="QBITTORRENT_USERNAME",
        repr=False,
    )
    qbittorrent_password: SecretStr = Field(
        ...,
        validation_alias="QBITTORRENT_PASSWORD",
        repr=False,
    )
    default_upload_limit_bps: int = Field(
        default=102400,
        validation_alias="DEFAULT_UPLOAD_LIMIT_BPS",
        gt=0,
    )
    retention_days: int = Field(default=14, validation_alias="RETENTION_DAYS")
    data_dir: Path = Field(default=Path("/app/data"), validation_alias="DATA_DIR")
    timezone: str = Field(default="Asia/Shanghai", validation_alias="TZ")
    log_level: str = Field(default="INFO", validation_alias="LOG_LEVEL")

    model_config = SettingsConfigDict(
        case_sensitive=False,
        extra="ignore",
        frozen=True,
        hide_input_in_errors=True,
        validate_default=True,
    )

    @field_validator("telegram_allowed_user_ids", mode="before")
    @classmethod
    def parse_allowed_user_ids(cls, value: object) -> tuple[int, ...]:
        """Parse the comma-separated Telegram allowlist into an immutable tuple."""

        if isinstance(value, str):
            parts = [part.strip() for part in value.split(",")]
        elif isinstance(value, tuple):
            parts = list(value)
        elif isinstance(value, list):
            parts = value
        else:
            raise ValueError("TELEGRAM_ALLOWED_USER_IDS must be comma-separated integers")

        parsed: list[int] = []
        seen: set[int] = set()
        for part in parts:
            if isinstance(part, int):
                user_id = part
            elif isinstance(part, str) and part:
                try:
                    user_id = int(part)
                except ValueError as exc:
                    raise ValueError(
                        "TELEGRAM_ALLOWED_USER_IDS must be comma-separated integers"
                    ) from exc
            else:
                raise ValueError("TELEGRAM_ALLOWED_USER_IDS must not contain empty values")

            if user_id <= 0:
                raise ValueError("TELEGRAM_ALLOWED_USER_IDS must contain positive integers")
            if user_id not in seen:
                seen.add(user_id)
                parsed.append(user_id)

        if not parsed:
            raise ValueError("TELEGRAM_ALLOWED_USER_IDS must contain at least one user id")
        return tuple(parsed)

    @field_validator("qbittorrent_url")
    @classmethod
    def validate_qbittorrent_url(cls, value: str) -> str:
        parsed = urlparse(value)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("QBITTORRENT_URL must be an HTTP or HTTPS URL")
        return value.rstrip("/")

    @field_validator("retention_days")
    @classmethod
    def validate_retention_days(cls, value: int) -> int:
        if value != 14:
            raise ValueError("RETENTION_DAYS must be exactly 14 for this baseline")
        return value

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("TZ must not be empty")
        return value

    @field_validator("log_level")
    @classmethod
    def normalize_log_level(cls, value: str) -> str:
        normalized = value.upper()
        if normalized == "WARN":
            normalized = "WARNING"
        allowed_levels = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        if normalized not in allowed_levels:
            raise ValueError("LOG_LEVEL must be one of DEBUG, INFO, WARNING, ERROR, CRITICAL")
        return normalized

    @field_serializer(
        "telegram_bot_token",
        "telegram_allowed_user_ids",
        "qbittorrent_url",
        "qbittorrent_username",
        "qbittorrent_password",
    )
    def serialize_sensitive_fields(self, value: object) -> str:
        if isinstance(value, tuple):
            return f"<redacted:{len(value)} ids>"
        return "<redacted>"

    def to_safe_dict(self) -> dict[str, Any]:
        """Return a redacted dictionary suitable for logs or diagnostics."""

        return self.model_dump()


def load_settings() -> AppSettings:
    """Load settings and raise a sanitized exception on validation failure."""

    try:
        return AppSettings()  # type: ignore[call-arg]
    except ValidationError as exc:
        message = redact_sensitive(str(exc))
        raise ConfigError(f"Invalid application configuration: {message}") from None
