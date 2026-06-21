"""Application-facing view models for Telegram rendering."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class AddItemView:
    input_fingerprint: str
    torrent_hash: str | None
    status: str
    name: str | None
    error_summary: str | None = None


@dataclass(frozen=True, slots=True)
class AddResultView:
    items: list[AddItemView]
    success_count: int
    duplicate_count: int
    failure_count: int


@dataclass(frozen=True, slots=True)
class StatusView:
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
class TorrentListItemView:
    torrent_hash: str
    name: str
    progress: float
    state: str
    download_speed_bps: int
    upload_speed_bps: int
    eta_seconds: int | None
    is_managed: bool


@dataclass(frozen=True, slots=True)
class TorrentListView:
    items: list[TorrentListItemView]
    page: int
    total_pages: int
    page_size: int
    total_items: int


@dataclass(frozen=True, slots=True)
class TorrentDetailView:
    torrent_hash: str
    name: str
    state: str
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
    is_managed: bool
    retention_policy: str | None
    scheduled_delete_at: str | None
    instance_id: int | None
