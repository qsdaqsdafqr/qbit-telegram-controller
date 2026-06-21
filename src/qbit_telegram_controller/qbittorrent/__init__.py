"""qBittorrent service contracts and adapters."""

from .adapter import QBittorrentAdapter
from .contracts import QBittorrentService
from .exceptions import (
    DuplicateTorrent,
    InvalidDownloadInput,
    QBittorrentAuthenticationError,
    QBittorrentError,
    QBittorrentUnavailable,
    TorrentAddFailed,
    TorrentCorrelationFailed,
    TorrentNotFound,
    TorrentOperationFailed,
    TransientQBittorrentError,
)
from .fake import FakeQBittorrentService
from .inputs import normalize_text_download_inputs, normalize_torrent_file
from .models import (
    AddDownloadBatchResult,
    AddDownloadItemResult,
    AddDownloadRequest,
    AddDownloadStatus,
    ConnectionState,
    DownloadInputType,
    GlobalStatus,
    NormalizedDownloadInput,
    QBittorrentConnectionStatus,
    TorrentDetail,
    TorrentListQuery,
    TorrentOperationResult,
    TorrentState,
)

__all__ = [
    "AddDownloadBatchResult",
    "AddDownloadItemResult",
    "AddDownloadRequest",
    "AddDownloadStatus",
    "ConnectionState",
    "DownloadInputType",
    "DuplicateTorrent",
    "FakeQBittorrentService",
    "GlobalStatus",
    "InvalidDownloadInput",
    "NormalizedDownloadInput",
    "QBittorrentAdapter",
    "QBittorrentAuthenticationError",
    "QBittorrentConnectionStatus",
    "QBittorrentError",
    "QBittorrentService",
    "QBittorrentUnavailable",
    "TorrentAddFailed",
    "TorrentCorrelationFailed",
    "TorrentDetail",
    "TorrentListQuery",
    "TorrentNotFound",
    "TorrentOperationFailed",
    "TorrentOperationResult",
    "TorrentState",
    "TransientQBittorrentError",
    "normalize_text_download_inputs",
    "normalize_torrent_file",
]
