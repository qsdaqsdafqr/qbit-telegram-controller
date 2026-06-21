from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from qbit_telegram_controller.application import ApplicationError, TorrentApplicationService
from qbit_telegram_controller.qbittorrent import (
    AddDownloadRequest,
    FakeQBittorrentService,
    normalize_text_download_inputs,
)
from qbit_telegram_controller.storage import Base, CallbackType, RetentionPolicy, StorageRepository

HASH = "0123456789abcdef0123456789abcdef01234567"


@pytest.fixture()
async def repository() -> AsyncIterator[StorageRepository]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    try:
        session_factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
        yield StorageRepository(session_factory)
    finally:
        await engine.dispose()


async def test_add_downloads_persists_managed_instance_and_duplicate_is_idempotent(
    repository: StorageRepository,
) -> None:
    qbit = FakeQBittorrentService()
    service = TorrentApplicationService(qbittorrent=qbit, repository=repository)
    item = normalize_text_download_inputs(HASH)[0]

    added = await service.add_downloads(
        user_id=1001,
        inputs=[item],
        retention_policy=RetentionPolicy.KEEP_FOREVER,
    )
    duplicate = await service.add_downloads(
        user_id=1001,
        inputs=[item],
        retention_policy=RetentionPolicy.KEEP_FOREVER,
    )
    detail = await service.get_detail(user_id=1001, torrent_hash=HASH)

    assert added.success_count == 1
    assert duplicate.duplicate_count == 1
    assert detail.is_managed
    assert detail.retention_policy == RetentionPolicy.KEEP_FOREVER.value


async def test_status_list_and_downloading_views_merge_management_state(
    repository: StorageRepository,
) -> None:
    qbit = FakeQBittorrentService()
    service = TorrentApplicationService(qbittorrent=qbit, repository=repository)
    items = [
        normalize_text_download_inputs(char * 40)[0] for char in ["a", "b", "c", "d", "e", "f"]
    ]

    await service.add_downloads(
        user_id=1001,
        inputs=items,
        retention_policy=RetentionPolicy.KEEP_FOREVER,
    )
    await qbit.pause_torrent(items[-1].btih or "")

    status = await service.get_status(user_id=1001)
    first_page = await service.list_torrents(user_id=1001, page=1)
    last_page = await service.list_torrents(user_id=1001, page=99)
    downloading = await service.list_torrents(user_id=1001, page=1, downloading_only=True)

    assert status.total_torrents == 6
    assert first_page.page_size == 5
    assert len(first_page.items) == 5
    assert all(item.is_managed for item in first_page.items)
    assert last_page.page == 2
    assert len(last_page.items) == 1
    assert all(item.state == "DOWNLOADING" for item in downloading.items)


async def test_pause_resume_delete_confirmation_is_one_time(
    repository: StorageRepository,
) -> None:
    qbit = FakeQBittorrentService()
    service = TorrentApplicationService(qbittorrent=qbit, repository=repository)
    item = normalize_text_download_inputs(HASH)[0]
    await service.add_downloads(
        user_id=1001,
        inputs=[item],
        retention_policy=RetentionPolicy.KEEP_FOREVER,
    )

    await service.pause_torrent(user_id=1001, torrent_hash=HASH)
    paused = await service.get_detail(user_id=1001, torrent_hash=HASH)
    await service.resume_torrent(user_id=1001, torrent_hash=HASH)
    confirmation = await service.request_delete_confirmation(
        user_id=1001,
        torrent_hash=HASH,
        now=datetime(2026, 6, 1, tzinfo=UTC),
    )
    deleted = await service.confirm_delete(
        user_id=1001,
        token=confirmation.token,
        now=datetime(2026, 6, 1, tzinfo=UTC) + timedelta(seconds=1),
    )
    repeated = await service.confirm_delete(
        user_id=1001,
        token=confirmation.token,
        now=datetime(2026, 6, 1, tzinfo=UTC) + timedelta(seconds=2),
    )

    assert paused.state == "PAUSED"
    assert deleted.operation_result == "SUCCESS"
    assert repeated.operation_result == "EXPIRED"


async def test_retention_update_rejects_external_and_updates_managed(
    repository: StorageRepository,
) -> None:
    qbit = FakeQBittorrentService()
    service = TorrentApplicationService(qbittorrent=qbit, repository=repository)
    item = normalize_text_download_inputs(HASH)[0]
    await qbit.add_download(AddDownloadRequest(items=[item]))

    with pytest.raises(ApplicationError):
        await service.update_retention_policy(
            user_id=1001,
            torrent_hash=HASH,
            retention_policy=RetentionPolicy.DELETE_14_DAYS_AFTER_COMPLETION,
        )

    managed_item = normalize_text_download_inputs("b" * 40)[0]
    await service.add_downloads(
        user_id=1001,
        inputs=[managed_item],
        retention_policy=RetentionPolicy.KEEP_FOREVER,
    )
    detail = await service.update_retention_policy(
        user_id=1001,
        torrent_hash=managed_item.btih or "",
        retention_policy=RetentionPolicy.DELETE_14_DAYS_AFTER_COMPLETION,
    )

    assert detail.retention_policy == RetentionPolicy.DELETE_14_DAYS_AFTER_COMPLETION.value


async def test_callback_tokens_resolve_without_consuming_and_expire(
    repository: StorageRepository,
) -> None:
    service = TorrentApplicationService(
        qbittorrent=FakeQBittorrentService(),
        repository=repository,
    )
    now = datetime(2026, 6, 1, tzinfo=UTC)

    token = await service.create_callback_token(
        user_id=1001,
        callback_type=CallbackType.PAGE,
        context={"list_filter": "ALL", "page": 2},
        now=now,
    )
    first = await service.resolve_callback_token(
        user_id=1001,
        token=token,
        callback_type=CallbackType.PAGE,
        now=now + timedelta(minutes=1),
    )
    second = await service.resolve_callback_token(
        user_id=1001,
        token=token,
        callback_type=CallbackType.PAGE,
        now=now + timedelta(minutes=2),
    )
    expired = await service.resolve_callback_token(
        user_id=1001,
        token=token,
        callback_type=CallbackType.PAGE,
        now=now + timedelta(minutes=31),
    )

    assert first == {"list_filter": "ALL", "page": 2}
    assert second == first
    assert expired is None
