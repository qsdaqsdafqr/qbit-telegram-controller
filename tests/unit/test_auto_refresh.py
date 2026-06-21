from __future__ import annotations

import asyncio

from qbit_telegram_controller.scheduler import AutoRefreshSessionManager


async def test_auto_refresh_replaces_existing_user_session() -> None:
    first_calls = 0
    second_calls = 0
    manager = AutoRefreshSessionManager(interval_seconds=0.01, duration_seconds=0.2)

    async def first_refresh() -> None:
        nonlocal first_calls
        first_calls += 1

    async def second_refresh() -> None:
        nonlocal second_calls
        second_calls += 1

    manager.start(1001, first_refresh)
    manager.start(1001, second_refresh)
    await asyncio.sleep(0.05)

    assert manager.is_active(1001)
    assert first_calls == 0
    assert second_calls > 0

    manager.stop(1001)
    await asyncio.sleep(0)
    assert not manager.is_active(1001)


async def test_auto_refresh_session_expires_after_duration() -> None:
    calls = 0
    manager = AutoRefreshSessionManager(interval_seconds=0.01, duration_seconds=0.03)

    async def refresh() -> None:
        nonlocal calls
        calls += 1

    manager.start(1001, refresh)
    await asyncio.sleep(0.08)

    assert calls > 0
    assert not manager.is_active(1001)
