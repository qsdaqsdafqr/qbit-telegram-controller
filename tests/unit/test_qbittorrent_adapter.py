from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from qbit_telegram_controller.qbittorrent import (
    AddDownloadRequest,
    AddDownloadStatus,
    QBittorrentAdapter,
    TorrentListQuery,
    TorrentState,
    normalize_text_download_inputs,
)

HASH = "0123456789abcdef0123456789abcdef01234567"


@dataclass(slots=True)
class RawTorrent:
    hash: str
    name: str
    progress: float
    state: str
    dlspeed: int
    upspeed: int
    eta: int
    added_on: int
    size: int
    total_size: int
    downloaded: int
    uploaded: int
    ratio: float
    num_leechs: int
    num_seeds: int
    category: str
    tags: str
    save_path: str
    completion_on: int
    auto_tmm: bool
    up_limit: int
    deleted: bool = False


class RawClient:
    def __init__(self) -> None:
        self.logged_in = False
        self.torrents: dict[str, RawTorrent] = {}
        self.deleted_with_files = False

    def auth_log_in(self) -> None:
        self.logged_in = True

    def app_version(self) -> str:
        return "v5.0.0"

    def transfer_info(self) -> dict[str, int]:
        return {"dl_info_speed": 100, "up_info_speed": 20}

    def sync_maindata(self) -> dict[str, dict[str, int]]:
        return {"server_state": {"free_space_on_disk": 4096, "dht_nodes": 12}}

    def torrents_info(self, **kwargs: object) -> list[RawTorrent]:
        torrent_hashes = kwargs.get("torrent_hashes")
        torrents = [torrent for torrent in self.torrents.values() if not torrent.deleted]
        if isinstance(torrent_hashes, str):
            torrents = [torrent for torrent in torrents if torrent.hash == torrent_hashes]
        return torrents

    def torrents_add(self, **kwargs: object) -> str:
        raw = RawTorrent(
            hash=HASH,
            name="Adapter Test",
            progress=0.25,
            state="downloading",
            dlspeed=100,
            upspeed=20,
            eta=60,
            added_on=int(datetime(2026, 6, 1, tzinfo=UTC).timestamp()),
            size=1024,
            total_size=1024,
            downloaded=256,
            uploaded=64,
            ratio=0.5,
            num_leechs=2,
            num_seeds=3,
            category="",
            tags="",
            save_path="/downloads",
            completion_on=0,
            auto_tmm=bool(kwargs.get("use_auto_torrent_management")),
            up_limit=int(kwargs["upload_limit"]),
        )
        self.torrents[HASH] = raw
        return HASH

    def torrents_pause(self, *, torrent_hashes: str) -> None:
        self.torrents[torrent_hashes].state = "pausedDL"

    def torrents_resume(self, *, torrent_hashes: str) -> None:
        self.torrents[torrent_hashes].state = "downloading"

    def torrents_delete(self, *, delete_files: bool, torrent_hashes: str) -> None:
        self.deleted_with_files = delete_files
        self.torrents[torrent_hashes].deleted = True

    def torrents_set_upload_limit(self, *, limit: int, torrent_hashes: str) -> None:
        self.torrents[torrent_hashes].up_limit = limit

    def torrents_set_auto_management(self, *, enable: bool, torrent_hashes: str) -> None:
        self.torrents[torrent_hashes].auto_tmm = enable


async def test_adapter_adds_and_verifies_defaults_through_thread_boundary() -> None:
    client = RawClient()
    adapter = QBittorrentAdapter(url="", username="", password="", client=client)
    item = normalize_text_download_inputs(HASH)[0]

    result = await adapter.add_download(AddDownloadRequest(items=[item]))
    detail = await adapter.get_torrent_detail(HASH)

    assert client.logged_in
    assert result.success_count == 1
    assert result.results[0].status == AddDownloadStatus.ADDED
    assert result.results[0].verified_auto_management
    assert result.results[0].verified_upload_limit_bps == 102400
    assert detail.automatic_management is True
    assert detail.upload_limit_bps == 102400
    assert detail.state == TorrentState.DOWNLOADING


async def test_adapter_status_list_detail_and_control_methods() -> None:
    client = RawClient()
    adapter = QBittorrentAdapter(url="", username="", password="", client=client)
    item = normalize_text_download_inputs(HASH)[0]
    await adapter.add_download(AddDownloadRequest(items=[item]))

    status = await adapter.get_global_status()
    all_torrents = await adapter.list_torrents(TorrentListQuery())
    downloading = await adapter.list_torrents(TorrentListQuery(TorrentState.DOWNLOADING))
    paused = await adapter.pause_torrent(HASH)
    resumed = await adapter.resume_torrent(HASH)
    deleted = await adapter.delete_torrent_with_files(HASH)
    deleted_again = await adapter.delete_torrent_with_files(HASH)

    assert status.version == "v5.0.0"
    assert status.total_torrents == 1
    assert status.download_speed_bps == 100
    assert status.free_space_bytes == 4096
    assert [torrent.torrent_hash for torrent in all_torrents] == [HASH]
    assert [torrent.torrent_hash for torrent in downloading] == [HASH]
    assert paused.operation_result == "SUCCESS"
    assert resumed.operation_result == "SUCCESS"
    assert deleted.operation_result == "SUCCESS"
    assert client.deleted_with_files
    assert deleted_again.operation_result == "IDEMPOTENT_NOOP"
