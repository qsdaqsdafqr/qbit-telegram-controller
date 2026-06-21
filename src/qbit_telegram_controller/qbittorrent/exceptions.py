"""Domain exceptions for qBittorrent service operations."""

from __future__ import annotations


class QBittorrentError(RuntimeError):
    """Base class for stable, sanitized qBittorrent domain exceptions."""

    code = "QBittorrentError"
    retryable = False

    def __init__(
        self,
        safe_message: str,
        *,
        cause_type: str | None = None,
        retryable: bool | None = None,
    ) -> None:
        super().__init__(safe_message)
        self.safe_message = safe_message
        self.cause_type = cause_type
        if retryable is not None:
            self.retryable = retryable


class QBittorrentUnavailable(QBittorrentError):
    code = "QBittorrentUnavailable"
    retryable = True


class QBittorrentAuthenticationError(QBittorrentError):
    code = "QBittorrentAuthenticationError"


class TorrentNotFound(QBittorrentError):
    code = "TorrentNotFound"


class DuplicateTorrent(QBittorrentError):
    code = "DuplicateTorrent"


class InvalidDownloadInput(QBittorrentError):
    code = "InvalidDownloadInput"


class TorrentAddFailed(QBittorrentError):
    code = "TorrentAddFailed"


class TorrentOperationFailed(QBittorrentError):
    code = "TorrentOperationFailed"


class TorrentCorrelationFailed(QBittorrentError):
    code = "TorrentCorrelationFailed"


class TransientQBittorrentError(QBittorrentError):
    code = "TransientQBittorrentError"
    retryable = True
