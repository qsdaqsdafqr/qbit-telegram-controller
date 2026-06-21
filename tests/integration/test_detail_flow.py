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
from qbit_telegram_controller.telegram import handle_callback_query
from qbit_telegram_controller.telegram.handlers import handle_list_command

HASH = "a" * 40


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
        await service.add_downloads(
            user_id=1001,
            inputs=[normalize_text_download_inputs(HASH)[0]],
            retention_policy=RetentionPolicy.KEEP_FOREVER,
        )
        yield service
    finally:
        await engine.dispose()


async def test_detail_callback_renders_safe_hash_and_refresh_buttons(
    application: TorrentApplicationService,
) -> None:
    message = Message()
    await handle_list_command(message, application=application)
    _text, list_keyboard = message.answers[-1]
    detail_callback = _first_callback_data(list_keyboard)
    assert detail_callback is not None
    assert HASH not in detail_callback

    callback = Callback(detail_callback, message)
    manager = AutoRefreshSessionManager(interval_seconds=0.01, duration_seconds=0.02)

    await handle_callback_query(callback, application=application, auto_refresh=manager)

    detail_text, detail_keyboard = message.edits[-1]
    assert "Name:" in detail_text
    assert "Hash: aaaaaaaa...aaaaaa" in detail_text
    assert HASH not in detail_text
    assert "Managed by bot: yes" in detail_text
    assert _button_callback_data(detail_keyboard, "Refresh") is not None
    assert _button_callback_data(detail_keyboard, "Auto refresh") is not None
    assert _button_callback_data(detail_keyboard, "Back") is not None


async def test_auto_refresh_start_and_stop_update_single_session(
    application: TorrentApplicationService,
) -> None:
    message = Message()
    manager = AutoRefreshSessionManager(interval_seconds=0.01, duration_seconds=0.05)
    await handle_list_command(message, application=application)
    detail_callback = _first_callback_data(message.answers[-1][1])
    assert detail_callback is not None
    await handle_callback_query(
        Callback(detail_callback, message),
        application=application,
        auto_refresh=manager,
    )
    auto_callback = _button_callback_data(message.edits[-1][1], "Auto refresh")
    assert auto_callback is not None

    await handle_callback_query(
        Callback(auto_callback, message),
        application=application,
        auto_refresh=manager,
    )

    assert manager.is_active(1001)
    assert "Auto refresh: active" in message.edits[-1][0]
    stop_callback = _button_callback_data(message.edits[-1][1], "Stop auto")
    assert stop_callback is not None

    await handle_callback_query(
        Callback(stop_callback, message),
        application=application,
        auto_refresh=manager,
    )

    assert not manager.is_active(1001)
    assert "Auto refresh: off" in message.edits[-1][0]


def _first_callback_data(keyboard: object | None) -> str | None:
    rows = getattr(keyboard, "inline_keyboard", [])
    if not rows:
        return None
    return rows[0][0].callback_data


def _button_callback_data(keyboard: object | None, text: str) -> str | None:
    for row in getattr(keyboard, "inline_keyboard", []):
        for button in row:
            if button.text == text:
                return button.callback_data
    return None
