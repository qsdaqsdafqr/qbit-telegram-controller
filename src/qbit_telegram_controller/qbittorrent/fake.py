"""In-memory qBittorrent service implementation for tests and application wiring."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from .exceptions import (
    InvalidDownloadInput,
    QBittorrentAuthenticationError,
    QBittorrentUnavailable,
    TorrentNotFound,
    TorrentOperationFailed,
)
from .models import (
    AddDownloadBatchResult,
    AddDownloadItemResult,
    AddDownloadRequest,
    AddDownloadStatus,
    ConnectionState,
    GlobalStatus,
    QBittorrentConnectionStatus,
    TorrentDetail,
    TorrentListQuery,
    TorrentOperationResult,
    TorrentState,
    TorrentSummary,
)


@dataclass(slots=True)
class _FakeTorrent:
    torrent_hash: str
    name: str
    state: TorrentState
    progress: float
    added_at: datetime
    size_bytes: int | None
    automatic_management: bool
    upload_limit_bps: int
    download_speed_bps: int = 0
    upload_speed_bps: int = 0
    completed_at: datetime | None = None
    deleted: bool = False


class FakeQBittorrentService:
    """Contract-faithful in-memory qBittorrent service."""

    def __init__(
        self,
        *,
        version: str = "fake-qbittorrent/1.0",
        unavailable: bool = False,
        auth_failed: bool = False,
        fail_add_verification: bool = False,
    ) -> None:
        self.version = version
        self.unavailable = unavailable
        self.auth_failed = auth_failed
        self.fail_add_verification = fail_add_verification
        self._torrents: dict[str, _FakeTorrent] = {}

    async def check_connection(self) -> QBittorrentConnectionStatus:
        self._raise_if_unavailable()
        return QBittorrentConnectionStatus(state=ConnectionState.ONLINE, version=self.version)

    async def get_global_status(self) -> GlobalStatus:
        self._raise_if_unavailable()
        torrents = [torrent for torrent in self._torrents.values() if not torrent.deleted]
        return GlobalStatus(
            online=True,
            version=self.version,
            total_torrents=len(torrents),
            downloading_count=sum(
                torrent.state == TorrentState.DOWNLOADING for torrent in torrents
            ),
            seeding_count=sum(torrent.state == TorrentState.SEEDING for torrent in torrents),
            paused_count=sum(torrent.state == TorrentState.PAUSED for torrent in torrents),
            error_count=sum(torrent.state == TorrentState.ERROR for torrent in torrents),
            download_speed_bps=sum(torrent.download_speed_bps for torrent in torrents),
            upload_speed_bps=sum(torrent.upload_speed_bps for torrent in torrents),
            free_space_bytes=None,
            dht_nodes=None,
        )

    async def list_torrents(self, query: TorrentListQuery) -> list[TorrentSummary]:
        self._raise_if_unavailable()
        torrents = [torrent for torrent in self._torrents.values() if not torrent.deleted]
        if query.state_filter is not None:
            torrents = [torrent for torrent in torrents if torrent.state == query.state_filter]
        torrents.sort(key=lambda torrent: torrent.added_at, reverse=True)
        return [
            TorrentSummary(
                torrent_hash=torrent.torrent_hash,
                name=torrent.name,
                progress=torrent.progress,
                state=torrent.state,
                download_speed_bps=torrent.download_speed_bps,
                upload_speed_bps=torrent.upload_speed_bps,
                eta_seconds=None,
                added_at=torrent.added_at,
                size_bytes=torrent.size_bytes,
            )
            for torrent in torrents
        ]

    async def get_torrent_detail(self, torrent_hash: str) -> TorrentDetail:
        torrent = self._get_existing_torrent(torrent_hash)
        return TorrentDetail(
            torrent_hash=torrent.torrent_hash,
            name=torrent.name,
            state=torrent.state,
            progress=torrent.progress,
            total_size_bytes=torrent.size_bytes,
            downloaded_bytes=None,
            uploaded_bytes=None,
            download_speed_bps=torrent.download_speed_bps,
            upload_speed_bps=torrent.upload_speed_bps,
            eta_seconds=None,
            ratio=None,
            peers=None,
            seeds=None,
            category=None,
            tags=[],
            save_path=None,
            added_at=torrent.added_at,
            completed_at=torrent.completed_at,
            automatic_management=torrent.automatic_management,
            upload_limit_bps=torrent.upload_limit_bps,
        )

    async def add_download(self, request: AddDownloadRequest) -> AddDownloadBatchResult:
        self._raise_if_unavailable()
        results: list[AddDownloadItemResult] = []
        for item in request.items:
            if item.is_pure_v2 or item.btih is None:
                invalid_input = InvalidDownloadInput("input cannot be correlated to a v1 BTIH")
                results.append(_failed_result(item.safe_fingerprint, invalid_input))
                continue

            torrent_hash = item.btih.lower()
            existing = self._torrents.get(torrent_hash)
            if existing is not None and not existing.deleted:
                results.append(
                    AddDownloadItemResult(
                        input_fingerprint=item.safe_fingerprint,
                        torrent_hash=torrent_hash,
                        status=AddDownloadStatus.DUPLICATE,
                        name=existing.name,
                        verified_auto_management=existing.automatic_management,
                        verified_upload_limit_bps=existing.upload_limit_bps,
                        verified_not_paused=existing.state != TorrentState.PAUSED,
                    )
                )
                continue

            automatic_management = request.automatic_management and not self.fail_add_verification
            upload_limit = request.upload_limit_bps
            if self.fail_add_verification:
                upload_limit = 0
            torrent = _FakeTorrent(
                torrent_hash=torrent_hash,
                name=item.display_label,
                state=TorrentState.DOWNLOADING,
                progress=0.0,
                added_at=datetime.now(UTC),
                size_bytes=item.size_bytes,
                automatic_management=automatic_management,
                upload_limit_bps=upload_limit,
            )
            self._torrents[torrent_hash] = torrent
            verified = (
                torrent.automatic_management
                and torrent.upload_limit_bps == request.upload_limit_bps
                and torrent.state != TorrentState.PAUSED
            )
            if not verified:
                verification_error = TorrentOperationFailed("add verification failed")
                results.append(
                    _failed_result(
                        item.safe_fingerprint,
                        verification_error,
                        torrent_hash=torrent_hash,
                    )
                )
                continue
            results.append(
                AddDownloadItemResult(
                    input_fingerprint=item.safe_fingerprint,
                    torrent_hash=torrent_hash,
                    status=AddDownloadStatus.ADDED,
                    name=torrent.name,
                    verified_auto_management=True,
                    verified_upload_limit_bps=request.upload_limit_bps,
                    verified_not_paused=True,
                )
            )
        return AddDownloadBatchResult(results=results)

    async def pause_torrent(self, torrent_hash: str) -> TorrentOperationResult:
        torrent = self._get_existing_torrent(torrent_hash)
        torrent.state = TorrentState.PAUSED
        return TorrentOperationResult(
            torrent_hash=torrent.torrent_hash,
            operation_result="SUCCESS",
            message="paused",
        )

    async def resume_torrent(self, torrent_hash: str) -> TorrentOperationResult:
        torrent = self._get_existing_torrent(torrent_hash)
        if torrent.progress >= 1.0:
            torrent.state = TorrentState.SEEDING
        else:
            torrent.state = TorrentState.DOWNLOADING
        return TorrentOperationResult(
            torrent_hash=torrent.torrent_hash,
            operation_result="SUCCESS",
            message="resumed",
        )

    async def delete_torrent_with_files(self, torrent_hash: str) -> TorrentOperationResult:
        self._raise_if_unavailable()
        torrent = self._torrents.get(torrent_hash.lower())
        if torrent is None or torrent.deleted:
            return TorrentOperationResult(
                torrent_hash=torrent_hash.lower(),
                operation_result="IDEMPOTENT_NOOP",
                message="already deleted",
            )
        torrent.deleted = True
        return TorrentOperationResult(
            torrent_hash=torrent.torrent_hash,
            operation_result="SUCCESS",
            message="deleted with files",
        )

    async def mark_completed(
        self,
        torrent_hash: str,
        *,
        completed_at: datetime | None = None,
    ) -> None:
        torrent = self._get_existing_torrent(torrent_hash)
        torrent.progress = 1.0
        torrent.state = TorrentState.SEEDING
        torrent.completed_at = completed_at or datetime.now(UTC)

    async def set_torrent_upload_limit(
        self,
        torrent_hash: str,
        limit_bps: int,
    ) -> TorrentOperationResult:
        if limit_bps <= 0:
            raise TorrentOperationFailed("upload limit must be greater than zero")
        torrent = self._get_existing_torrent(torrent_hash)
        torrent.upload_limit_bps = limit_bps
        return TorrentOperationResult(torrent_hash=torrent.torrent_hash, operation_result="SUCCESS")

    async def set_automatic_management(
        self,
        torrent_hash: str,
        enabled: bool,
    ) -> TorrentOperationResult:
        torrent = self._get_existing_torrent(torrent_hash)
        torrent.automatic_management = enabled
        return TorrentOperationResult(torrent_hash=torrent.torrent_hash, operation_result="SUCCESS")

    def _get_existing_torrent(self, torrent_hash: str) -> _FakeTorrent:
        self._raise_if_unavailable()
        normalized_hash = torrent_hash.lower()
        torrent = self._torrents.get(normalized_hash)
        if torrent is None or torrent.deleted:
            raise TorrentNotFound("torrent was not found")
        return torrent

    def _raise_if_unavailable(self) -> None:
        if self.auth_failed:
            raise QBittorrentAuthenticationError("qBittorrent authentication failed")
        if self.unavailable:
            raise QBittorrentUnavailable("qBittorrent is unavailable")


def _failed_result(
    input_fingerprint: str,
    error: Exception,
    *,
    torrent_hash: str | None = None,
) -> AddDownloadItemResult:
    code = getattr(error, "code", type(error).__name__)
    safe_message = getattr(error, "safe_message", str(error))
    return AddDownloadItemResult(
        input_fingerprint=input_fingerprint,
        torrent_hash=torrent_hash,
        status=AddDownloadStatus.FAILED,
        error_code=code,
        error_summary=safe_message,
    )
