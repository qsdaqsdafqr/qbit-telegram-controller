from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from qbit_telegram_controller.application import TorrentApplicationService
from qbit_telegram_controller.qbittorrent import FakeQBittorrentService
from qbit_telegram_controller.scheduler import AutoRefreshSessionManager
from qbit_telegram_controller.storage import Base, StorageRepository
from qbit_telegram_controller.telegram import (
    handle_add_text_message,
    handle_callback_query,
    handle_torrent_file_message,
)

HASH = "0123456789abcdef0123456789abcdef01234567"
MAGNET = f"magnet:?xt=urn:btih:{HASH}&dn=Example"


@dataclass(slots=True)
class User:
    id: int


class Message:
    def __init__(self, text: str = "", user_id: int = 1001) -> None:
        self.text = text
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
async def harness() -> AsyncIterator[tuple[TorrentApplicationService, FakeQBittorrentService]]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    try:
        session_factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
        qbit = FakeQBittorrentService()
        repository = StorageRepository(session_factory)
        yield TorrentApplicationService(qbittorrent=qbit, repository=repository), qbit
    finally:
        await engine.dispose()


async def test_text_add_requires_retention_selection_before_submit(
    harness: tuple[TorrentApplicationService, FakeQBittorrentService],
) -> None:
    application, qbit = harness
    message = Message(text=HASH)

    await handle_add_text_message(message, application=application)

    review_text, review_keyboard = message.answers[-1]
    assert "Recognized downloads" in review_text
    assert "Keep forever" in _button_texts(review_keyboard)
    assert (await qbit.get_global_status()).total_torrents == 0

    select_callback = _button_callback_data(review_keyboard, "Keep forever")
    assert select_callback is not None
    manager = AutoRefreshSessionManager(interval_seconds=0.01, duration_seconds=0.02)
    await handle_callback_query(
        Callback(select_callback, message),
        application=application,
        auto_refresh=manager,
    )

    confirm_text, confirm_keyboard = message.edits[-1]
    assert "Ready to add 1 download(s)." in confirm_text
    assert (await qbit.get_global_status()).total_torrents == 0

    confirm_callback = _button_callback_data(confirm_keyboard, "Confirm add")
    assert confirm_callback is not None
    await handle_callback_query(
        Callback(confirm_callback, message),
        application=application,
        auto_refresh=manager,
    )

    result_text, _result_keyboard = message.edits[-1]
    assert "Add result" in result_text
    assert "Added: 1" in result_text
    assert (await qbit.get_global_status()).total_torrents == 1


async def test_magnet_add_opens_detail_after_submit(
    harness: tuple[TorrentApplicationService, FakeQBittorrentService],
) -> None:
    application, qbit = harness
    message = Message(text=MAGNET)

    await handle_add_text_message(message, application=application)

    select_callback = _button_callback_data(message.answers[-1][1], "Keep forever")
    assert select_callback is not None
    manager = AutoRefreshSessionManager(interval_seconds=0.01, duration_seconds=0.02)
    await handle_callback_query(
        Callback(select_callback, message),
        application=application,
        auto_refresh=manager,
    )
    confirm_callback = _button_callback_data(message.edits[-1][1], "Confirm add")
    assert confirm_callback is not None
    confirm = Callback(confirm_callback, message)

    await handle_callback_query(
        confirm,
        application=application,
        auto_refresh=manager,
    )

    detail_text, detail_keyboard = message.edits[-1]
    assert confirm.answers == ["Add submitted. Opened detail."]
    assert "Name:" in detail_text
    assert "Hash: 01234567...234567" in detail_text
    assert "Progress: " in detail_text
    assert "▱" in detail_text
    assert _button_callback_data(detail_keyboard, "Refresh") is not None
    assert (await qbit.get_global_status()).total_torrents == 1


async def test_text_add_can_be_cancelled_before_submit(
    harness: tuple[TorrentApplicationService, FakeQBittorrentService],
) -> None:
    application, qbit = harness
    message = Message(text=HASH)
    await handle_add_text_message(message, application=application)
    cancel_callback = _button_callback_data(message.answers[-1][1], "Cancel")
    assert cancel_callback is not None

    await handle_callback_query(
        Callback(cancel_callback, message),
        application=application,
        auto_refresh=AutoRefreshSessionManager(interval_seconds=0.01, duration_seconds=0.02),
    )

    assert message.edits[-1][0] == "Cancelled."
    assert (await qbit.get_global_status()).total_torrents == 0


async def test_invalid_text_add_returns_safe_error(
    harness: tuple[TorrentApplicationService, FakeQBittorrentService],
) -> None:
    application, _qbit = harness
    message = Message(text="hello world")

    await handle_add_text_message(message, application=application)

    assert message.answers[-1][0].startswith("Cannot add download:")
    assert "Magnet" in message.answers[-1][0]


async def test_torrent_file_add_flow_and_pure_v2_rejection(
    harness: tuple[TorrentApplicationService, FakeQBittorrentService],
) -> None:
    application, qbit = harness
    message = Message()
    content = _v1_torrent_content()

    await handle_torrent_file_message(
        message,
        application=application,
        filename="example.torrent",
        content=content,
    )

    review_text, review_keyboard = message.answers[-1]
    assert "TORRENT_FILE" in review_text
    select_callback = _button_callback_data(review_keyboard, "Delete after 14 days")
    assert select_callback is not None
    manager = AutoRefreshSessionManager(interval_seconds=0.01, duration_seconds=0.02)
    await handle_callback_query(
        Callback(select_callback, message),
        application=application,
        auto_refresh=manager,
    )
    confirm_callback = _button_callback_data(message.edits[-1][1], "Confirm add")
    assert confirm_callback is not None
    await handle_callback_query(
        Callback(confirm_callback, message),
        application=application,
        auto_refresh=manager,
    )

    assert "Added: 1" in message.edits[-1][0]
    assert (await qbit.get_global_status()).total_torrents == 1

    invalid_message = Message()
    await handle_torrent_file_message(
        invalid_message,
        application=application,
        filename="pure.torrent",
        content=_pure_v2_torrent_content(),
    )

    assert "pure v2 torrents are not supported" in invalid_message.answers[-1][0]


def _button_callback_data(keyboard: object | None, text: str) -> str | None:
    for row in getattr(keyboard, "inline_keyboard", []):
        for button in row:
            if button.text == text:
                return button.callback_data
    return None


def _button_texts(keyboard: object | None) -> list[str]:
    return [
        button.text
        for row in getattr(keyboard, "inline_keyboard", [])
        for button in row
    ]


def _v1_torrent_content() -> bytes:
    info = (
        b"d"
        b"6:lengthi123e"
        b"4:name4:test"
        b"12:piece lengthi16384e"
        b"6:pieces20:aaaaaaaaaaaaaaaaaaaa"
        b"e"
    )
    return b"d8:announce14:http://tracker4:info" + info + b"e"


def _pure_v2_torrent_content() -> bytes:
    info = b"d12:meta versioni2e4:name4:teste"
    return b"d4:info" + info + b"e"
