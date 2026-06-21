"""Telegram authorization middleware."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware

from qbit_telegram_controller.auth import AuthorizationService

UNAUTHORIZED_MESSAGE = "Access denied."


class TelegramAuthorizationMiddleware(BaseMiddleware):
    """Reject unauthorized Telegram users before business handlers run."""

    def __init__(self, authorization: AuthorizationService) -> None:
        self._authorization = authorization

    async def __call__(
        self,
        handler: Callable[[Any, dict[str, Any]], Awaitable[Any]],
        event: Any,
        data: dict[str, Any],
    ) -> Any:
        user = data.get("event_from_user") or getattr(event, "from_user", None)
        user_id = getattr(user, "id", None)
        if not isinstance(user_id, int) or not self._authorization.is_authorized(user_id):
            answer = getattr(event, "answer", None)
            if callable(answer):
                await answer(UNAUTHORIZED_MESSAGE)
            return None
        data["authorized_user_id"] = user_id
        return await handler(event, data)
