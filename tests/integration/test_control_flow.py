from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from qbit_telegram_controller.application import TorrentApplicationService
from qbit_telegram_controller.qbittorrent import (
    AddDownloadRequest,
    FakeQBittorrentService,
    normalize_text_download_inputs,
)
from qbit_telegram_controller.scheduler import AutoRefreshSessionManager
from qbit_telegram_controller.storage import Base, CallbackType, RetentionPolicy, StorageRepository
from qbit_telegram_controller.telegram import (
    EXPIRED_CALLBACK_MESSAGE,
    encode_callback_data,
    handle_callback_query,
)
from qbit_telegram_controller.telegram.handlers import handle_list_command

HASH = "0123456789abcdef0123456789abcdef01234567"
EXTERNAL_HASH = "b" * 40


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
async def harness() -> AsyncIterator[tuple[TorrentApplicationService, FakeQBittorrentService]]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    try:
        session_factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
        qbit = FakeQBittorrentService()
        repository = StorageRepository(session_factory)
        application = TorrentApplicationService(qbittorrent=qbit, repository=repository)
        await application.add_downloads(
            user_id=1001,
            inputs=[normalize_text_download_inputs(HASH)[0]],
            retention_policy=RetentionPolicy.KEEP_FOREVER,
        )
        yield application, qbit
    finally:
        await engine.dispose()


async def test_pause_and_resume_callbacks_refresh_detail(
    harness: tuple[TorrentApplicationService, FakeQBittorrentService],
) -> None:
    application, qbit = harness
    message = Message()
    manager = AutoRefreshSessionManager(interval_seconds=0.01, duration_seconds=0.02)
    detail_keyboard = await _open_detail(message, application, manager)

    pause_callback = _button_callback_data(detail_keyboard, "Pause")
    assert pause_callback is not None
    pause = Callback(pause_callback, message)
    await handle_callback_query(pause, application=application, auto_refresh=manager)

    assert pause.answers == ["Paused."]
    assert "State: PAUSED" in message.edits[-1][0]
    assert (await qbit.get_torrent_detail(HASH)).state.value == "PAUSED"

    resume_callback = _button_callback_data(message.edits[-1][1], "Resume")
    assert resume_callback is not None
    resume = Callback(resume_callback, message)
    await handle_callback_query(resume, application=application, auto_refresh=manager)

    assert resume.answers == ["Resumed."]
    assert "State: DOWNLOADING" in message.edits[-1][0]


async def test_delete_confirmation_is_one_time_and_deletes_files_semantics(
    harness: tuple[TorrentApplicationService, FakeQBittorrentService],
) -> None:
    application, qbit = harness
    message = Message()
    manager = AutoRefreshSessionManager(interval_seconds=0.01, duration_seconds=0.02)
    detail_keyboard = await _open_detail(message, application, manager)

    delete_request_callback = _button_callback_data(detail_keyboard, "Delete task")
    assert delete_request_callback is not None
    await handle_callback_query(
        Callback(delete_request_callback, message),
        application=application,
        auto_refresh=manager,
    )

    confirm_text, confirm_keyboard = message.edits[-1]
    assert "Delete task and local files?" in confirm_text
    assert "always deletes qBittorrent local files" in confirm_text
    confirm_callback = _button_callback_data(confirm_keyboard, "Confirm delete files")
    assert confirm_callback is not None

    confirmed = Callback(confirm_callback, message)
    await handle_callback_query(confirmed, application=application, auto_refresh=manager)

    assert confirmed.answers == ["Deleted."]
    assert "Delete result" in message.edits[-1][0]
    assert (await qbit.get_global_status()).total_torrents == 0

    repeated = Callback(confirm_callback, message)
    await handle_callback_query(repeated, application=application, auto_refresh=manager)

    assert repeated.answers == [EXPIRED_CALLBACK_MESSAGE]
    assert (await qbit.get_global_status()).total_torrents == 0


async def test_retention_update_refreshes_managed_detail_and_rejects_external(
    harness: tuple[TorrentApplicationService, FakeQBittorrentService],
) -> None:
    application, qbit = harness
    message = Message()
    manager = AutoRefreshSessionManager(interval_seconds=0.01, duration_seconds=0.02)
    detail_keyboard = await _open_detail(message, application, manager)

    retention_callback = _button_callback_data(detail_keyboard, "Delete after 14 days")
    assert retention_callback is not None
    updated = Callback(retention_callback, message)
    await handle_callback_query(updated, application=application, auto_refresh=manager)

    assert updated.answers == ["Retention updated."]
    assert "Retention: Delete 14 days after completion" in message.edits[-1][0]

    await qbit.add_download(
        AddDownloadRequest(items=[normalize_text_download_inputs(EXTERNAL_HASH)[0]])
    )
    external_token = await application.create_callback_token(
        user_id=1001,
        callback_type=CallbackType.RETENTION_UPDATE,
        context={
            "torrent_hash": EXTERNAL_HASH,
            "retention_policy": RetentionPolicy.DELETE_14_DAYS_AFTER_COMPLETION.value,
            "list_filter": "ALL",
            "page": 1,
        },
        torrent_hash=EXTERNAL_HASH,
    )
    external_message = Message()

    await handle_callback_query(
        Callback(
            encode_callback_data(CallbackType.RETENTION_UPDATE, external_token),
            external_message,
        ),
        application=application,
        auto_refresh=manager,
    )

    assert "external torrent retention policy cannot be changed" in external_message.edits[-1][0]


async def _open_detail(
    message: Message,
    application: TorrentApplicationService,
    manager: AutoRefreshSessionManager,
) -> object | None:
    await handle_list_command(message, application=application)
    detail_callback = _first_callback_data(message.answers[-1][1])
    assert detail_callback is not None
    await handle_callback_query(
        Callback(detail_callback, message),
        application=application,
        auto_refresh=manager,
    )
    return message.edits[-1][1]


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
