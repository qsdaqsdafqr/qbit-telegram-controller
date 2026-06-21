from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pytest

from qbit_telegram_controller.auth import AuthorizationService, UnauthorizedAccess
from qbit_telegram_controller.telegram import (
    UNAUTHORIZED_MESSAGE,
    TelegramAuthorizationMiddleware,
)


@dataclass(slots=True)
class User:
    id: int


class Event:
    def __init__(self, user_id: int | None) -> None:
        self.from_user = User(user_id) if user_id is not None else None
        self.answers: list[str] = []

    async def answer(self, text: str) -> None:
        self.answers.append(text)


def test_authorization_service_uses_static_allowlist() -> None:
    service = AuthorizationService((1001, 1002))

    assert service.is_authorized(1001)
    assert not service.is_authorized(9999)
    assert service.require_authorized(1002) == 1002
    with pytest.raises(UnauthorizedAccess):
        service.require_authorized(None)


async def test_authorization_middleware_blocks_unauthorized_user() -> None:
    middleware = TelegramAuthorizationMiddleware(AuthorizationService((1001,)))
    event = Event(9999)
    called = False

    async def handler(_event: Any, _data: dict[str, Any]) -> None:
        nonlocal called
        called = True

    result = await middleware(handler, event, {})

    assert result is None
    assert not called
    assert event.answers == [UNAUTHORIZED_MESSAGE]


async def test_authorization_middleware_passes_authorized_user() -> None:
    middleware = TelegramAuthorizationMiddleware(AuthorizationService((1001,)))
    event = Event(1001)
    seen_user_id: int | None = None

    async def handler(_event: Any, data: dict[str, Any]) -> str:
        nonlocal seen_user_id
        seen_user_id = data["authorized_user_id"]
        return "ok"

    result = await middleware(handler, event, {})

    assert result == "ok"
    assert seen_user_id == 1001
    assert event.answers == []
