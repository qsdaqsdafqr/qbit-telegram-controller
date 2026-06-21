"""qBittorrent state mapping."""

from __future__ import annotations

from .models import TorrentState

_STATE_MAP = {
    "downloading": TorrentState.DOWNLOADING,
    "metadl": TorrentState.DOWNLOADING,
    "forceddl": TorrentState.DOWNLOADING,
    "stalleddl": TorrentState.DOWNLOADING,
    "allocating": TorrentState.DOWNLOADING,
    "uploading": TorrentState.SEEDING,
    "forcedup": TorrentState.SEEDING,
    "stalledup": TorrentState.SEEDING,
    "pauseddl": TorrentState.PAUSED,
    "pausedup": TorrentState.PAUSED,
    "stoppeddl": TorrentState.PAUSED,
    "stoppedup": TorrentState.PAUSED,
    "checkingdl": TorrentState.CHECKING,
    "checkingup": TorrentState.CHECKING,
    "checkingresumedata": TorrentState.CHECKING,
    "queueddl": TorrentState.QUEUED,
    "queuedup": TorrentState.QUEUED,
    "error": TorrentState.ERROR,
    "missingfiles": TorrentState.ERROR,
}


def map_qbittorrent_state(raw_state: str, *, progress: float | None = None) -> TorrentState:
    """Map qBittorrent native state strings to the service enum."""

    normalized = raw_state.replace("_", "").lower()
    mapped = _STATE_MAP.get(normalized)
    if mapped is not None:
        return mapped
    if progress == 1.0:
        return TorrentState.COMPLETED
    return TorrentState.UNKNOWN
