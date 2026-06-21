"""Telegram user authorization helpers."""

from __future__ import annotations


class UnauthorizedAccess(RuntimeError):
    """Raised when a Telegram user is not in the configured allowlist."""


class AuthorizationService:
    """Immutable allowlist-based authorization service."""

    def __init__(self, allowed_user_ids: tuple[int, ...]) -> None:
        self._allowed_user_ids = frozenset(allowed_user_ids)

    def is_authorized(self, user_id: int | None) -> bool:
        return user_id is not None and user_id in self._allowed_user_ids

    def require_authorized(self, user_id: int | None) -> int:
        if user_id is None or user_id not in self._allowed_user_ids:
            raise UnauthorizedAccess("unauthorized telegram user")
        return user_id
