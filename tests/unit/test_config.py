from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from qbit_telegram_controller.config import AppSettings, ConfigError, load_settings

FAKE_TOKEN = "123456:" + "A" * 32
FAKE_ALLOWED_IDS = "111111111,222222222"
FAKE_QBIT_PASSWORD = "qbit-password"

REQUIRED_ENV = {
    "TELEGRAM_BOT_TOKEN": FAKE_TOKEN,
    "TELEGRAM_ALLOWED_USER_IDS": FAKE_ALLOWED_IDS,
    "QBITTORRENT_URL": "http://127.0.0.1:8080",
    "QBITTORRENT_USERNAME": "qbit-user",
    "QBITTORRENT_PASSWORD": FAKE_QBIT_PASSWORD,
}


@pytest.fixture(autouse=True)
def clean_required_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    for key in [
        *REQUIRED_ENV,
        "DEFAULT_UPLOAD_LIMIT_BPS",
        "RETENTION_DAYS",
        "DATA_DIR",
        "TZ",
        "LOG_LEVEL",
    ]:
        monkeypatch.delenv(key, raising=False)
    yield


def set_required_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key, value in REQUIRED_ENV.items():
        monkeypatch.setenv(key, value)


def test_settings_load_defaults_and_parse_allowed_users(monkeypatch: pytest.MonkeyPatch) -> None:
    set_required_env(monkeypatch)

    settings = AppSettings()

    assert settings.telegram_allowed_user_ids == (111111111, 222222222)
    assert settings.default_upload_limit_bps == 102400
    assert settings.retention_days == 14
    assert settings.data_dir == Path("/app/data")
    assert settings.timezone == "Asia/Shanghai"
    assert settings.log_level == "INFO"


def test_settings_missing_required_fails_safely() -> None:
    with pytest.raises(ConfigError) as exc_info:
        load_settings()

    message = str(exc_info.value)
    assert "Invalid application configuration" in message
    assert "TELEGRAM_BOT_TOKEN" in message
    assert "123456" not in message


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("TELEGRAM_ALLOWED_USER_IDS", "111111111,not-a-user"),
        ("TELEGRAM_ALLOWED_USER_IDS", "111111111,0"),
        ("DEFAULT_UPLOAD_LIMIT_BPS", "0"),
        ("RETENTION_DAYS", "7"),
        ("LOG_LEVEL", "VERBOSE"),
    ],
)
def test_settings_reject_invalid_values(
    monkeypatch: pytest.MonkeyPatch,
    key: str,
    value: str,
) -> None:
    set_required_env(monkeypatch)
    monkeypatch.setenv(key, value)

    with pytest.raises(ValueError) as exc_info:
        AppSettings()

    message = str(exc_info.value)
    assert "not-a-user" not in message
    assert "111111111" not in message
    assert "qbit-password" not in message


def test_settings_repr_and_safe_export_redact_sensitive_values(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    set_required_env(monkeypatch)

    settings = AppSettings()
    rendered = repr(settings)
    exported = str(settings.to_safe_dict())

    for output in (rendered, exported):
        assert FAKE_TOKEN not in output
        assert "111111111" not in output
        assert "222222222" not in output
        assert "qbit-user" not in output
        assert FAKE_QBIT_PASSWORD not in output
        assert "http://127.0.0.1:8080" not in output
