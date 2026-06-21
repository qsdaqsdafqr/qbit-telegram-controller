from __future__ import annotations

import os

import pytest

from qbit_telegram_controller.qbittorrent import QBittorrentAdapter


@pytest.mark.skipif(
    os.getenv("QBITTORRENT_CONTRACT_TESTS") != "1",
    reason="requires a disposable qBittorrent instance and explicit opt-in",
)
async def test_qbittorrent_adapter_contract_connection() -> None:
    adapter = QBittorrentAdapter(
        url=os.environ["QBITTORRENT_URL"],
        username=os.environ["QBITTORRENT_USERNAME"],
        password=os.environ["QBITTORRENT_PASSWORD"],
    )

    status = await adapter.check_connection()

    assert status.version
