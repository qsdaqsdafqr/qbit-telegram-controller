"""Runtime health checks."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

from qbit_telegram_controller.storage import StorageRepository


@dataclass(frozen=True, slots=True)
class HealthStatus:
    healthy: bool
    config_loaded: bool
    sqlite_ok: bool
    qbittorrent_ok: bool
    summary: str


class HealthSettings(Protocol):
    telegram_allowed_user_ids: tuple[int, ...]


class HealthQBittorrent(Protocol):
    async def check_connection(self) -> Any:
        """Return qBittorrent connection status."""


class HealthCheckService:
    """Check process dependencies without mutating business state."""

    def __init__(
        self,
        *,
        settings: HealthSettings,
        repository: StorageRepository,
        qbittorrent: HealthQBittorrent,
    ) -> None:
        self._settings = settings
        self._repository = repository
        self._qbittorrent = qbittorrent

    async def check(self) -> HealthStatus:
        config_loaded = bool(self._settings.telegram_allowed_user_ids)
        sqlite_ok = await self._repository.check_database()
        try:
            qbittorrent_status = await self._qbittorrent.check_connection()
            state = getattr(qbittorrent_status, "state", None)
            qbittorrent_ok = getattr(state, "value", None) == "ONLINE"
        except RuntimeError:
            qbittorrent_ok = False
        healthy = config_loaded and sqlite_ok and qbittorrent_ok
        return HealthStatus(
            healthy=healthy,
            config_loaded=config_loaded,
            sqlite_ok=sqlite_ok,
            qbittorrent_ok=qbittorrent_ok,
            summary="healthy" if healthy else "unhealthy",
        )
