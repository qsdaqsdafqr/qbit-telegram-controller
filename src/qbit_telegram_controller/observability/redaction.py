"""Sensitive value redaction for logs and diagnostic output."""

from __future__ import annotations

import logging
import re

_MAGNET_RE = re.compile(r"magnet:\?[^\s<>'\"]+", re.IGNORECASE)
_TELEGRAM_TOKEN_RE = re.compile(r"\b\d{5,}:[A-Za-z0-9_-]{20,}\b")
_AUTHORIZATION_RE = re.compile(r"(?i)(authorization\s*:\s*)[^\r\n]+")
_KEY_VALUE_SECRET_RE = re.compile(
    r"(?i)\b("
    r"password|passwd|pwd|token|access_token|bot_token|telegram_bot_token|"
    r"qbittorrent_password|qbittorrent_username"
    r")\s*=\s*([^\s,;]+)"
)
_ALLOWLIST_ENV_RE = re.compile(
    r"(?i)\b(TELEGRAM_ALLOWED_USER_IDS|telegram_allowed_user_ids)\s*[:=]\s*"
    r"(\[[^\]]*\]|\([^\)]*\)|[0-9][0-9, \t]*[0-9])"
)


def redact_sensitive(value: object) -> str:
    """Return text with credentials, allowlists, and full magnets removed."""

    text = str(value)
    text = _MAGNET_RE.sub("magnet:<redacted>", text)
    text = _TELEGRAM_TOKEN_RE.sub("<redacted-token>", text)
    text = _AUTHORIZATION_RE.sub(r"\1<redacted>", text)
    text = _ALLOWLIST_ENV_RE.sub(r"\1=<redacted>", text)
    text = _KEY_VALUE_SECRET_RE.sub(lambda match: f"{match.group(1)}=<redacted>", text)
    return text


class RedactingFilter(logging.Filter):
    """Logging filter that redacts formatted record messages."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = redact_sensitive(record.getMessage())
        record.args = ()
        return True


class RedactingFormatter(logging.Formatter):
    """Formatter that redacts the final rendered log line, including exceptions."""

    def format(self, record: logging.LogRecord) -> str:
        return redact_sensitive(super().format(record))
