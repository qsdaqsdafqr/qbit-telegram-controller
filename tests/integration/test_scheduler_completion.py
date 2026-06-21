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
from qbit_telegram_controller.scheduler import CompletionScanJob
from qbit_telegram_controller.storage import Base, RetentionPolicy, StorageRepository

HASH = "0123456789abcdef0123456789abcdef01234567"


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


async def test_completion_scan_marks_first_completion_and_sends_once(
    harness: Harness,
) -> None:
    completed_at = datetime(2026, 6, 1, tzinfo=UTC)
    await harness.application.add_downloads(
        user_id=1001,
        inputs=[normalize_text_download_inputs(HASH)[0]],
        retention_policy=RetentionPolicy.DELETE_14_DAYS_AFTER_COMPLETION,
    )
    await harness.qbit.mark_completed(HASH, completed_at=completed_at)
    notifications = NotificationService(
        repository=harness.repository,
        transport=harness.transport,
    )
    job = CompletionScanJob(
        qbittorrent=harness.qbit,
        repository=harness.repository,
        notifications=notifications,
    )

    await job.run(now=completed_at)
    await job.run(now=completed_at)

    instance = await harness.repository.get_active_instance_by_hash(HASH)
    assert instance is not None
    assert instance.completed_at == "2026-06-01T00:00:00.000000Z"
    assert instance.scheduled_delete_at == "2026-06-15T00:00:00.000000Z"
    assert instance.completion_notified == 1
    assert len(harness.transport.sent) == 1
    assert "Torrent completed" in harness.transport.sent[0].text
    assert "Scheduled delete: 2026-06-15T00:00:00.000000Z" in harness.transport.sent[0].text
