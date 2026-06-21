"""In-process auto-refresh session manager for Telegram detail pages."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable


class AutoRefreshSessionManager:
    """Run at most one bounded auto-refresh loop per Telegram user."""

    def __init__(
        self,
        *,
        interval_seconds: float = 5.0,
        duration_seconds: float = 60.0,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        if interval_seconds <= 0:
            raise ValueError("interval_seconds must be greater than zero")
        if duration_seconds <= 0:
            raise ValueError("duration_seconds must be greater than zero")
        self._interval_seconds = interval_seconds
        self._duration_seconds = duration_seconds
        self._sleep = sleep
        self._tasks: dict[int, asyncio.Task[None]] = {}

    def start(self, user_id: int, refresh_once: Callable[[], Awaitable[None]]) -> None:
        self.stop(user_id)
        self._tasks[user_id] = asyncio.create_task(self._run(user_id, refresh_once))

    def stop(self, user_id: int) -> bool:
        task = self._tasks.pop(user_id, None)
        if task is None:
            return False
        task.cancel()
        return True

    def is_active(self, user_id: int) -> bool:
        return user_id in self._tasks

    async def _run(self, user_id: int, refresh_once: Callable[[], Awaitable[None]]) -> None:
        loop = asyncio.get_running_loop()
        ends_at = loop.time() + self._duration_seconds
        try:
            while loop.time() < ends_at:
                await self._sleep(self._interval_seconds)
                if loop.time() > ends_at:
                    break
                await refresh_once()
        finally:
            self._tasks.pop(user_id, None)
