"""Container healthcheck entrypoint."""

from __future__ import annotations

import asyncio

from qbit_telegram_controller.config import load_settings
from qbit_telegram_controller.observability import HealthCheckService
from qbit_telegram_controller.qbittorrent import QBittorrentAdapter
from qbit_telegram_controller.storage import (
    StorageRepository,
    create_session_factory,
    sqlite_url_from_data_dir,
)


async def check() -> int:
    settings = load_settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    repository = StorageRepository(
        create_session_factory(sqlite_url_from_data_dir(settings.data_dir))
    )
    qbittorrent = QBittorrentAdapter(
        url=settings.qbittorrent_url,
        username=settings.qbittorrent_username.get_secret_value(),
        password=settings.qbittorrent_password.get_secret_value(),
    )
    status = await HealthCheckService(
        settings=settings,
        repository=repository,
        qbittorrent=qbittorrent,
    ).check()
    return 0 if status.healthy else 1


def main() -> None:
    raise SystemExit(asyncio.run(check()))


if __name__ == "__main__":
    main()
