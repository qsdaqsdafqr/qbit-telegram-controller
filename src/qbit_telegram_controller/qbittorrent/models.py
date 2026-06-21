"""DTOs and enums for the qBittorrent service boundary."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum


class DownloadInputType(StrEnum):
    MAGNET = "MAGNET"
    TORRENT_FILE = "TORRENT_FILE"
    TORRENT_URL = "TORRENT_URL"
    BTIH_HEX = "BTIH_HEX"
    BTIH_BASE32 = "BTIH_BASE32"


class AddDownloadStatus(StrEnum):
    ADDED = "ADDED"
    DUPLICATE = "DUPLICATE"
    FAILED = "FAILED"


class TorrentState(StrEnum):
    DOWNLOADING = "DOWNLOADING"
    SEEDING = "SEEDING"
    PAUSED = "PAUSED"
    COMPLETED = "COMPLETED"
    ERROR = "ERROR"
    CHECKING = "CHECKING"
    QUEUED = "QUEUED"
    UNKNOWN = "UNKNOWN"


class ConnectionState(StrEnum):
    ONLINE = "ONLINE"
    OFFLINE = "OFFLINE"
    AUTH_FAILED = "AUTH_FAILED"


@dataclass(frozen=True, slots=True)
class NormalizedDownloadInput:
    source_type: DownloadInputType
    canonical_uri: str
    btih: str | None
    safe_fingerprint: str
    display_label: str
    size_bytes: int | None = None
    is_hybrid: bool = False
    is_pure_v2: bool = False
    payload: bytes | None = field(default=None, repr=False, compare=False)


@dataclass(frozen=True, slots=True)
class AddDownloadRequest:
    items: list[NormalizedDownloadInput]
    start_immediately: bool = True
    automatic_management: bool = True
    upload_limit_bps: int = 102400
    correlation_timeout_seconds: float = 10.0

    def __post_init__(self) -> None:
        if not self.items:
            raise ValueError("add request must include at least one item")
        if not self.start_immediately:
            raise ValueError("add request must start immediately")
        if not self.automatic_management:
            raise ValueError("add request must enable automatic management")
        if self.upload_limit_bps <= 0:
            raise ValueError("upload_limit_bps must be greater than zero")
        if self.correlation_timeout_seconds <= 0:
            raise ValueError("correlation_timeout_seconds must be greater than zero")


@dataclass(frozen=True, slots=True)
class AddDownloadItemResult:
    input_fingerprint: str
    torrent_hash: str | None
    status: AddDownloadStatus
    name: str | None = None
    verified_auto_management: bool = False
    verified_upload_limit_bps: int | None = None
    verified_not_paused: bool = False
    error_code: str | None = None
    error_summary: str | None = None


@dataclass(frozen=True, slots=True)
class AddDownloadBatchResult:
    results: list[AddDownloadItemResult]
    success_count: int = field(init=False)
    duplicate_count: int = field(init=False)
    failure_count: int = field(init=False)

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "success_count",
            sum(result.status == AddDownloadStatus.ADDED for result in self.results),
        )
        object.__setattr__(
            self,
            "duplicate_count",
            sum(result.status == AddDownloadStatus.DUPLICATE for result in self.results),
        )
        object.__setattr__(
            self,
            "failure_count",
            sum(result.status == AddDownloadStatus.FAILED for result in self.results),
        )


@dataclass(frozen=True, slots=True)
class TorrentSummary:
    torrent_hash: str
    name: str
    progress: float
    state: TorrentState
    download_speed_bps: int
    upload_speed_bps: int
    eta_seconds: int | None
    added_at: datetime | None
    size_bytes: int | None


@dataclass(frozen=True, slots=True)
class TorrentDetail:
    torrent_hash: str
    name: str
    state: TorrentState
    progress: float
    total_size_bytes: int | None
    downloaded_bytes: int | None
    uploaded_bytes: int | None
    download_speed_bps: int
    upload_speed_bps: int
    eta_seconds: int | None
    ratio: float | None
    peers: int | None
    seeds: int | None
    category: str | None
    tags: list[str]
    save_path: str | None
    added_at: datetime | None
    completed_at: datetime | None
    automatic_management: bool | None
    upload_limit_bps: int | None


@dataclass(frozen=True, slots=True)
class GlobalStatus:
    online: bool
    version: str | None
    total_torrents: int
    downloading_count: int
    seeding_count: int
    paused_count: int
    error_count: int
    download_speed_bps: int
    upload_speed_bps: int
    free_space_bytes: int | None
    dht_nodes: int | None


@dataclass(frozen=True, slots=True)
class TorrentListQuery:
    state_filter: TorrentState | None = None


@dataclass(frozen=True, slots=True)
class TorrentOperationResult:
    torrent_hash: str
    operation_result: str
    message: str | None = None


@dataclass(frozen=True, slots=True)
class QBittorrentConnectionStatus:
    state: ConnectionState
    version: str | None = None
    safe_message: str | None = None
