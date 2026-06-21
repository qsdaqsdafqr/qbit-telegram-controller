"""Runtime wiring for the deployed Telegram bot."""

from __future__ import annotations

import asyncio

from qbit_telegram_controller.application import TorrentApplicationService
from qbit_telegram_controller.config import load_settings
from qbit_telegram_controller.qbittorrent import QBittorrentAdapter
from qbit_telegram_controller.storage import (
    StorageRepository,
    create_session_factory,
    sqlite_url_from_data_dir,
)
from qbit_telegram_controller.telegram import create_bot, create_dispatcher


async def run_bot() -> None:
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
    application = TorrentApplicationService(
        qbittorrent=qbittorrent,
        repository=repository,
        default_upload_limit_bps=settings.default_upload_limit_bps,
        retention_days=settings.retention_days,
    )
    bot = create_bot(settings)
    dispatcher = create_dispatcher(settings=settings, application=application)
    await dispatcher.start_polling(bot)


def main() -> None:
    asyncio.run(run_bot())
