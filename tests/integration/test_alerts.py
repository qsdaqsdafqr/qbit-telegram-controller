from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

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
from qbit_telegram_controller.scheduler import QBittorrentConnectionAlertJob, RetentionDeleteJob
from qbit_telegram_controller.storage import Base, RetentionPolicy, StorageRepository

HASH = "0123456789abcdef0123456789abcdef01234567"
NOW = datetime(2026, 6, 1, tzinfo=UTC)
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


async def test_qbittorrent_connection_alert_threshold_suppression_and_recovery(
    harness: Harness,
) -> None:
    harness.qbit.unavailable = True
    notifications = NotificationService(
        repository=harness.repository,
        transport=harness.transport,
    )
    job = QBittorrentConnectionAlertJob(
        qbittorrent=harness.qbit,
        repository=harness.repository,
        notifications=notifications,
        alert_recipient_user_ids=(1001,),
    )

    await job.run(now=NOW)
    await job.run(now=NOW + timedelta(minutes=1))
    await job.run(now=NOW + timedelta(minutes=2))
    await job.run(now=NOW + timedelta(minutes=3))

    assert len(harness.transport.sent) == 1
    assert "qBittorrent unavailable" in harness.transport.sent[0].text

    harness.qbit.unavailable = False
    await job.run(now=NOW + timedelta(minutes=4))

    assert len(harness.transport.sent) == 2
    assert "qBittorrent connection recovered" in harness.transport.sent[1].text


async def test_auto_delete_failures_emit_threshold_alert(
    harness: Harness,
) -> None:
    await harness.application.add_downloads(
        user_id=1001,
        inputs=[normalize_text_download_inputs(HASH)[0]],
        retention_policy=RetentionPolicy.DELETE_14_DAYS_AFTER_COMPLETION,
    )
    instance = await harness.repository.get_active_instance_by_hash(HASH)
    assert instance is not None
    await harness.repository.mark_instance_completed(
        instance.id,
        completed_at=NOW,
        retention_days=14,
    )
    harness.qbit.unavailable = True
    notifications = NotificationService(
        repository=harness.repository,
        transport=harness.transport,
    )
    job = RetentionDeleteJob(
        qbittorrent=harness.qbit,
        repository=harness.repository,
        notifications=notifications,
        alert_recipient_user_ids=(1001,),
    )

    await job.run(now=DUE_AT)
    await job.run(now=DUE_AT + timedelta(minutes=1))
    await job.run(now=DUE_AT + timedelta(minutes=2))

    assert len(harness.transport.sent) == 1
    assert "Auto-delete failures reached threshold" in harness.transport.sent[0].text
