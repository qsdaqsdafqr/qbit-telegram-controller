from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from qbit_telegram_controller.application import TorrentApplicationService
from qbit_telegram_controller.notifications import (
    InMemoryNotificationTransport,
    NotificationService,
)
from qbit_telegram_controller.qbittorrent import (
    FakeQBittorrentService,
    normalize_text_download_inputs,
)
from qbit_telegram_controller.scheduler import RetentionDeleteJob
from qbit_telegram_controller.storage import Base, RetentionPolicy, StorageRepository

HASH = "0123456789abcdef0123456789abcdef01234567"
FAILED_HASH = "b" * 40
COMPLETED_AT = datetime(2026, 6, 1, tzinfo=UTC)
DUE_AT = datetime(2026, 6, 15, tzinfo=UTC)


@dataclass(slots=True)
class Harness:
    application: TorrentApplicationService
    qbit: FakeQBittorrentService
    repository: StorageRepository
    transport: InMemoryNotificationTransport


@pytest.fixture()
async def harness() -> AsyncIterator[Harness]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    try:
        session_factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
        qbit = FakeQBittorrentService()
        repository = StorageRepository(session_factory)
        application = TorrentApplicationService(qbittorrent=qbit, repository=repository)
        transport = InMemoryNotificationTransport()
        yield Harness(application, qbit, repository, transport)
    finally:
        await engine.dispose()


async def test_retention_delete_removes_due_managed_torrent_and_notifies(
    harness: Harness,
) -> None:
    await _add_completed_managed_torrent(harness, HASH)
    notifications = NotificationService(
        repository=harness.repository,
        transport=harness.transport,
    )
    job = RetentionDeleteJob(
        qbittorrent=harness.qbit,
        repository=harness.repository,
        notifications=notifications,
    )

    await job.run(now=DUE_AT)

    assert (await harness.qbit.get_global_status()).total_torrents == 0
    assert await harness.repository.get_active_instance_by_hash(HASH) is None
    assert len(harness.transport.sent) == 1
    assert "Torrent auto-deleted" in harness.transport.sent[0].text


async def test_retention_delete_failure_keeps_instance_due_for_retry(
    harness: Harness,
) -> None:
    await _add_completed_managed_torrent(harness, FAILED_HASH)
    harness.qbit.unavailable = True
    notifications = NotificationService(
        repository=harness.repository,
        transport=harness.transport,
    )
    job = RetentionDeleteJob(
        qbittorrent=harness.qbit,
        repository=harness.repository,
        notifications=notifications,
    )

    await job.run(now=DUE_AT)

    instance = await harness.repository.get_active_instance_by_hash(FAILED_HASH)
    assert instance is not None
    assert instance.lifecycle_status == "COMPLETED"
    assert instance.auto_delete_failure_count == 1
    assert instance.last_error_summary == "qBittorrent is unavailable"
    assert harness.transport.sent == []
    assert len(await harness.repository.list_due_retention_instances(now=DUE_AT)) == 1


async def _add_completed_managed_torrent(harness: Harness, torrent_hash: str) -> None:
    await harness.application.add_downloads(
        user_id=1001,
        inputs=[normalize_text_download_inputs(torrent_hash)[0]],
        retention_policy=RetentionPolicy.DELETE_14_DAYS_AFTER_COMPLETION,
    )
    instance = await harness.repository.get_active_instance_by_hash(torrent_hash)
    assert instance is not None
    await harness.repository.mark_instance_completed(
        instance.id,
        completed_at=COMPLETED_AT,
        retention_days=14,
    )
