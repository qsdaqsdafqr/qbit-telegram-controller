"""Protocol for the qBittorrent service boundary."""

from __future__ import annotations

from typing import Protocol

from .models import (
    AddDownloadBatchResult,
    AddDownloadRequest,
    GlobalStatus,
    QBittorrentConnectionStatus,
    TorrentDetail,
    TorrentListQuery,
    TorrentOperationResult,
    TorrentSummary,
)


class QBittorrentService(Protocol):
    async def check_connection(self) -> QBittorrentConnectionStatus: ...

    async def get_global_status(self) -> GlobalStatus: ...

    async def list_torrents(self, query: TorrentListQuery) -> list[TorrentSummary]: ...

    async def get_torrent_detail(self, torrent_hash: str) -> TorrentDetail: ...

    async def add_download(self, request: AddDownloadRequest) -> AddDownloadBatchResult: ...

    async def pause_torrent(self, torrent_hash: str) -> TorrentOperationResult: ...

    async def resume_torrent(self, torrent_hash: str) -> TorrentOperationResult: ...

    async def delete_torrent_with_files(self, torrent_hash: str) -> TorrentOperationResult: ...

    async def set_torrent_upload_limit(
        self,
        torrent_hash: str,
        limit_bps: int,
    ) -> TorrentOperationResult: ...

    async def set_automatic_management(
        self,
        torrent_hash: str,
        enabled: bool,
    ) -> TorrentOperationResult: ...
