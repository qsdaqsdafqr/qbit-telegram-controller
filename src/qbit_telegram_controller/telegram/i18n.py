"""Telegram locale and command menu helpers."""

from __future__ import annotations

from typing import Any, Literal

from aiogram.types import BotCommand

Locale = Literal["en", "zh"]

CHINESE_LANGUAGE_CODES = ("zh", "zh-hans", "zh-cn", "zh-hant", "zh-tw", "zh-hk", "zh-sg")
COMMAND_MENU_LANGUAGE_CODES = ("zh",)


def locale_from_language_code(language_code: str | None) -> Locale:
    """Map Telegram language codes to supported bot locales."""

    if language_code is None:
        return "en"
    normalized = language_code.strip().lower().replace("_", "-")
    if normalized == "zh" or normalized.startswith("zh-"):
        return "zh"
    return "en"


def locale_from_event(event: Any) -> Locale:
    user = getattr(event, "from_user", None)
    language_code = getattr(user, "language_code", None)
    return locale_from_language_code(language_code if isinstance(language_code, str) else None)


def choose(locale: Locale, *, en: str, zh: str) -> str:
    return zh if locale == "zh" else en


def command_menu(locale: Locale) -> list[BotCommand]:
    if locale == "zh":
        commands = [
            ("status", "查看 qBittorrent 状态"),
            ("list", "查看全部种子"),
            ("downloading", "查看下载中任务"),
            ("help", "查看帮助"),
        ]
    else:
        commands = [
            ("status", "Show qBittorrent status"),
            ("list", "Show all torrents"),
            ("downloading", "Show downloading torrents"),
            ("help", "Show help"),
        ]
    return [
        BotCommand(command=command, description=description)
        for command, description in commands
    ]


def expired_callback_message(locale: Locale) -> str:
    return choose(
        locale,
        en="Operation expired. Reopen the page.",
        zh="操作已过期，请重新打开页面。",
    )
