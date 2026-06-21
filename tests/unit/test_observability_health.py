from __future__ import annotations

from collections.abc import AsyncIterator

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from qbit_telegram_controller.config import AppSettings
from qbit_telegram_controller.observability import HealthCheckService
from qbit_telegram_controller.qbittorrent import FakeQBittorrentService
from qbit_telegram_controller.storage import Base, StorageRepository

FAKE_TOKEN = "123456:" + "A" * 32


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


def _settings(monkeypatch: pytest.MonkeyPatch) -> AppSettings:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", FAKE_TOKEN)
    monkeypatch.setenv("TELEGRAM_ALLOWED_USER_IDS", "111111111")
    monkeypatch.setenv("QBITTORRENT_URL", "http://127.0.0.1:8080")
    monkeypatch.setenv("QBITTORRENT_USERNAME", "qbit-user")
    monkeypatch.setenv("QBITTORRENT_PASSWORD", "qbit-password")
    return AppSettings()


async def test_health_check_covers_config_sqlite_and_qbittorrent(
    monkeypatch: pytest.MonkeyPatch,
    repository: StorageRepository,
) -> None:
    qbit = FakeQBittorrentService()
    service = HealthCheckService(
        settings=_settings(monkeypatch),
        repository=repository,
        qbittorrent=qbit,
    )

    healthy = await service.check()
    qbit.unavailable = True
    unhealthy = await service.check()

    assert healthy.healthy
    assert healthy.config_loaded
    assert healthy.sqlite_ok
    assert healthy.qbittorrent_ok
    assert not unhealthy.healthy
    assert not unhealthy.qbittorrent_ok
