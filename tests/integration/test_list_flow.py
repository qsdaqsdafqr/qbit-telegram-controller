from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from qbit_telegram_controller.application import TorrentApplicationService
from qbit_telegram_controller.qbittorrent import (
    FakeQBittorrentService,
    normalize_text_download_inputs,
)
from qbit_telegram_controller.scheduler import AutoRefreshSessionManager
from qbit_telegram_controller.storage import Base, RetentionPolicy, StorageRepository
from qbit_telegram_controller.telegram import EXPIRED_CALLBACK_MESSAGE, handle_callback_query
from qbit_telegram_controller.telegram.handlers import handle_list_command


@dataclass(slots=True)
class User:
    id: int


class Message:
    def __init__(self, user_id: int = 1001) -> None:
        self.from_user = User(user_id)
        self.answers: list[tuple[str, object | None]] = []
        self.edits: list[tuple[str, object | None]] = []

    async def answer(self, text: str, reply_markup: object | None = None) -> None:
        self.answers.append((text, reply_markup))

    async def edit_text(self, text: str, reply_markup: object | None = None) -> None:
        self.edits.append((text, reply_markup))


class Callback:
    def __init__(self, data: str, message: Message, user_id: int = 1001) -> None:
        self.data = data
        self.message = message
        self.from_user = User(user_id)
        self.answers: list[str | None] = []

    async def answer(self, text: str | None = None) -> None:
        self.answers.append(text)


@pytest.fixture()
async def application() -> AsyncIterator[TorrentApplicationService]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    try:
        session_factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
        qbit = FakeQBittorrentService()
        repository = StorageRepository(session_factory)
        service = TorrentApplicationService(qbittorrent=qbit, repository=repository)
        items = [
            normalize_text_download_inputs(char * 40)[0]
            for char in ["a", "b", "c", "d", "e", "f"]
        ]
        await service.add_downloads(
            user_id=1001,
            inputs=items,
            retention_policy=RetentionPolicy.KEEP_FOREVER,
        )
        await qbit.pause_torrent(items[-1].btih or "")
        yield service
    finally:
        await engine.dispose()


async def test_list_command_renders_first_page_and_page_callback(
    application: TorrentApplicationService,
) -> None:
    message = Message()

    await handle_list_command(message, application=application)

    text, keyboard = message.answers[-1]
    assert "All torrents" in text
    assert "Page 1/2 - 6 total" in text
    assert text.count("\n   ") == 5
    next_callback = _button_callback_data(keyboard, "Next")
    assert next_callback is not None

    callback = Callback(next_callback, message)
    await handle_callback_query(
        callback,
        application=application,
        auto_refresh=AutoRefreshSessionManager(interval_seconds=0.01, duration_seconds=0.02),
    )

    edited_text, _edited_keyboard = message.edits[-1]
    assert "Page 2/2 - 6 total" in edited_text
    assert callback.answers == [None]


async def test_downloading_command_filters_and_expired_callback_is_safe(
    application: TorrentApplicationService,
) -> None:
    message = Message()

    await handle_list_command(message, application=application, downloading_only=True)

    text, _keyboard = message.answers[-1]
    assert "Downloading torrents" in text
    assert "PAUSED" not in text

    callback = Callback("v1:pg:missing-token", message)
    await handle_callback_query(
        callback,
        application=application,
        auto_refresh=AutoRefreshSessionManager(interval_seconds=0.01, duration_seconds=0.02),
    )

    assert callback.answers == [EXPIRED_CALLBACK_MESSAGE]


def _button_callback_data(keyboard: object | None, text: str) -> str | None:
    for row in getattr(keyboard, "inline_keyboard", []):
        for button in row:
            if button.text == text:
                return button.callback_data
    return None
