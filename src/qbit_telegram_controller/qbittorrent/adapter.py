"""Real qBittorrent adapter backed by `qbittorrent-api`."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from typing import Any, TypeVar

import qbittorrentapi

from qbit_telegram_controller.observability import redact_sensitive

from .exceptions import (
    DuplicateTorrent,
    InvalidDownloadInput,
    QBittorrentAuthenticationError,
    QBittorrentError,
    QBittorrentUnavailable,
    TorrentCorrelationFailed,
    TorrentNotFound,
    TorrentOperationFailed,
    TransientQBittorrentError,
)
from .models import (
    AddDownloadBatchResult,
    AddDownloadItemResult,
    AddDownloadRequest,
    AddDownloadStatus,
    ConnectionState,
    DownloadInputType,
    GlobalStatus,
    QBittorrentConnectionStatus,
    TorrentDetail,
    TorrentListQuery,
    TorrentOperationResult,
    TorrentState,
    TorrentSummary,
)
from .state import map_qbittorrent_state

T = TypeVar("T")


class QBittorrentAdapter:
    """Async service adapter that isolates synchronous qBittorrent API calls."""

    def __init__(
        self,
        *,
        url: str,
        username: str,
        password: str,
        request_timeout_seconds: float = 5.0,
        client: Any | None = None,
    ) -> None:
        self._client = client or qbittorrentapi.Client(
            host=url,
            username=username,
            password=password,
            REQUESTS_ARGS={"timeout": request_timeout_seconds},
            DISABLE_LOGGING_DEBUG_OUTPUT=True,
        )

    async def check_connection(self) -> QBittorrentConnectionStatus:
        version = await self._call(lambda: self._login_and_return(self._client.app_version))
        return QBittorrentConnectionStatus(state=ConnectionState.ONLINE, version=str(version))

    async def get_global_status(self) -> GlobalStatus:
        torrents = await self.list_torrents(TorrentListQuery())
        transfer_info = await self._call(lambda: self._login_and_return(self._client.transfer_info))
        sync_data = await self._call(lambda: self._login_and_return(self._client.sync_maindata))
        server_state = _get_mapping_value(sync_data, "server_state", {})
        return GlobalStatus(
            online=True,
            version=(await self.check_connection()).version,
            total_torrents=len(torrents),
            downloading_count=sum(item.state == TorrentState.DOWNLOADING for item in torrents),
            seeding_count=sum(item.state == TorrentState.SEEDING for item in torrents),
            paused_count=sum(item.state == TorrentState.PAUSED for item in torrents),
            error_count=sum(item.state == TorrentState.ERROR for item in torrents),
            download_speed_bps=_as_int(_get_value(transfer_info, "dl_info_speed"), default=0),
            upload_speed_bps=_as_int(_get_value(transfer_info, "up_info_speed"), default=0),
            free_space_bytes=_optional_int(_get_mapping_value(server_state, "free_space_on_disk")),
            dht_nodes=_optional_int(_get_mapping_value(server_state, "dht_nodes")),
        )

    async def list_torrents(self, query: TorrentListQuery) -> list[TorrentSummary]:
        raw_torrents = await self._call(
            lambda: self._login_and_return(
                self._client.torrents_info,
                sort="added_on",
                reverse=True,
            )
        )
        summaries = [_to_summary(raw) for raw in raw_torrents]
        if query.state_filter is not None:
            summaries = [summary for summary in summaries if summary.state == query.state_filter]
        return summaries

    async def get_torrent_detail(self, torrent_hash: str) -> TorrentDetail:
        normalized_hash = torrent_hash.lower()
        raw_torrents = await self._call(
            lambda: self._login_and_return(
                self._client.torrents_info,
                torrent_hashes=normalized_hash,
            )
        )
        raw_list = list(raw_torrents)
        if not raw_list:
            raise TorrentNotFound("torrent was not found")
        return _to_detail(raw_list[0])

    async def add_download(self, request: AddDownloadRequest) -> AddDownloadBatchResult:
        results: list[AddDownloadItemResult] = []
        for item in request.items:
            if item.is_pure_v2:
                results.append(
                    _failed_result(
                        item.safe_fingerprint,
                        InvalidDownloadInput("pure v2 unsupported"),
                    )
                )
                continue
            if item.btih is not None and await self._torrent_exists(item.btih):
                detail = await self.get_torrent_detail(item.btih)
                results.append(
                    AddDownloadItemResult(
                        input_fingerprint=item.safe_fingerprint,
                        torrent_hash=detail.torrent_hash,
                        status=AddDownloadStatus.DUPLICATE,
                        name=detail.name,
                        verified_auto_management=bool(detail.automatic_management),
                        verified_upload_limit_bps=detail.upload_limit_bps,
                        verified_not_paused=detail.state != TorrentState.PAUSED,
                    )
                )
                continue

            try:
                response = await self._add_one(item, request)
                torrent_hash = item.btih or _extract_hash_from_add_response(response)
                if torrent_hash is None:
                    raise TorrentCorrelationFailed("added torrent could not be correlated")
                torrent_hash = torrent_hash.lower()
                await self.set_automatic_management(torrent_hash, request.automatic_management)
                await self.set_torrent_upload_limit(torrent_hash, request.upload_limit_bps)
                detail = await self.get_torrent_detail(torrent_hash)
                if detail.state == TorrentState.PAUSED:
                    raise TorrentOperationFailed("added torrent is paused after verification")
                results.append(
                    AddDownloadItemResult(
                        input_fingerprint=item.safe_fingerprint,
                        torrent_hash=torrent_hash,
                        status=AddDownloadStatus.ADDED,
                        name=detail.name,
                        verified_auto_management=detail.automatic_management is True,
                        verified_upload_limit_bps=detail.upload_limit_bps,
                        verified_not_paused=True,
                    )
                )
            except QBittorrentError as exc:
                results.append(_failed_result(item.safe_fingerprint, exc))
        return AddDownloadBatchResult(results=results)

    async def pause_torrent(self, torrent_hash: str) -> TorrentOperationResult:
        detail = await self.get_torrent_detail(torrent_hash)
        await self._call(
            lambda: self._login_and_return(
                self._client.torrents_pause,
                torrent_hashes=detail.torrent_hash,
            )
        )
        return TorrentOperationResult(torrent_hash=detail.torrent_hash, operation_result="SUCCESS")

    async def resume_torrent(self, torrent_hash: str) -> TorrentOperationResult:
        detail = await self.get_torrent_detail(torrent_hash)
        await self._call(
            lambda: self._login_and_return(
                self._client.torrents_resume,
                torrent_hashes=detail.torrent_hash,
            )
        )
        return TorrentOperationResult(torrent_hash=detail.torrent_hash, operation_result="SUCCESS")

    async def delete_torrent_with_files(self, torrent_hash: str) -> TorrentOperationResult:
        normalized_hash = torrent_hash.lower()
        try:
            detail = await self.get_torrent_detail(normalized_hash)
        except TorrentNotFound:
            return TorrentOperationResult(
                torrent_hash=normalized_hash,
                operation_result="IDEMPOTENT_NOOP",
                message="already deleted",
            )
        await self._call(
            lambda: self._login_and_return(
                self._client.torrents_delete,
                delete_files=True,
                torrent_hashes=detail.torrent_hash,
            )
        )
        return TorrentOperationResult(torrent_hash=detail.torrent_hash, operation_result="SUCCESS")

    async def set_torrent_upload_limit(
        self,
        torrent_hash: str,
        limit_bps: int,
    ) -> TorrentOperationResult:
        if limit_bps <= 0:
            raise TorrentOperationFailed("upload limit must be greater than zero")
        detail = await self.get_torrent_detail(torrent_hash)
        await self._call(
            lambda: self._login_and_return(
                self._client.torrents_set_upload_limit,
                limit=limit_bps,
                torrent_hashes=detail.torrent_hash,
            )
        )
        verified = await self.get_torrent_detail(detail.torrent_hash)
        if verified.upload_limit_bps != limit_bps:
            raise TorrentOperationFailed("upload limit verification failed")
        return TorrentOperationResult(torrent_hash=detail.torrent_hash, operation_result="SUCCESS")

    async def set_automatic_management(
        self,
        torrent_hash: str,
        enabled: bool,
    ) -> TorrentOperationResult:
        detail = await self.get_torrent_detail(torrent_hash)
        await self._call(
            lambda: self._login_and_return(
                self._client.torrents_set_auto_management,
                enable=enabled,
                torrent_hashes=detail.torrent_hash,
            )
        )
        verified = await self.get_torrent_detail(detail.torrent_hash)
        if verified.automatic_management is not enabled:
            raise TorrentOperationFailed("automatic management verification failed")
        return TorrentOperationResult(torrent_hash=detail.torrent_hash, operation_result="SUCCESS")

    async def _add_one(self, item: Any, request: AddDownloadRequest) -> Any:
        kwargs: dict[str, Any] = {
            "upload_limit": request.upload_limit_bps,
            "use_auto_torrent_management": request.automatic_management,
            "is_paused": not request.start_immediately,
            "is_stopped": not request.start_immediately,
        }
        if item.source_type == DownloadInputType.TORRENT_FILE:
            if item.payload is None:
                raise InvalidDownloadInput("torrent file payload is missing")
            kwargs["torrent_files"] = item.payload
        else:
            kwargs["urls"] = item.canonical_uri
        return await self._call(lambda: self._login_and_return(self._client.torrents_add, **kwargs))

    async def _torrent_exists(self, torrent_hash: str) -> bool:
        try:
            await self.get_torrent_detail(torrent_hash)
        except TorrentNotFound:
            return False
        return True

    def _login_and_return(self, method: Callable[..., T], *args: Any, **kwargs: Any) -> T:
        self._client.auth_log_in()
        return method(*args, **kwargs)

    async def _call(self, func: Callable[[], T]) -> T:
        try:
            return await asyncio.to_thread(func)
        except qbittorrentapi.LoginFailed as exc:
            raise QBittorrentAuthenticationError(
                "qBittorrent authentication failed",
                cause_type=type(exc).__name__,
            ) from exc
        except (qbittorrentapi.Unauthorized401Error, qbittorrentapi.Forbidden403Error) as exc:
            raise QBittorrentAuthenticationError(
                "qBittorrent authentication failed",
                cause_type=type(exc).__name__,
            ) from exc
        except qbittorrentapi.NotFound404Error as exc:
            raise TorrentNotFound("torrent was not found", cause_type=type(exc).__name__) from exc
        except qbittorrentapi.Conflict409Error as exc:
            raise DuplicateTorrent("torrent already exists", cause_type=type(exc).__name__) from exc
        except qbittorrentapi.APIConnectionError as exc:
            raise QBittorrentUnavailable(
                "qBittorrent is unavailable",
                cause_type=type(exc).__name__,
            ) from exc
        except qbittorrentapi.HTTP5XXError as exc:
            raise TransientQBittorrentError(
                "qBittorrent returned a temporary server error",
                cause_type=type(exc).__name__,
            ) from exc
        except qbittorrentapi.APIError as exc:
            safe_message = redact_sensitive(str(exc))
            raise TorrentOperationFailed(safe_message, cause_type=type(exc).__name__) from exc


def _to_summary(raw: Any) -> TorrentSummary:
    progress = _as_float(_get_value(raw, "progress"), default=0.0)
    return TorrentSummary(
        torrent_hash=str(_get_value(raw, "hash", "")).lower(),
        name=str(_get_value(raw, "name", "")),
        progress=progress,
        state=map_qbittorrent_state(str(_get_value(raw, "state", "")), progress=progress),
        download_speed_bps=_as_int(_get_value(raw, "dlspeed"), default=0),
        upload_speed_bps=_as_int(_get_value(raw, "upspeed"), default=0),
        eta_seconds=_optional_int(_get_value(raw, "eta")),
        added_at=_timestamp_to_utc(_get_value(raw, "added_on")),
        size_bytes=_optional_int(_get_value(raw, "size")),
    )


def _to_detail(raw: Any) -> TorrentDetail:
    summary = _to_summary(raw)
    completed_at = _timestamp_to_utc(
        _get_first_value(raw, ["completion_on", "completed_on", "completed"])
    )
    tags = _parse_tags(_get_value(raw, "tags"))
    return TorrentDetail(
        torrent_hash=summary.torrent_hash,
        name=summary.name,
        state=summary.state,
        progress=summary.progress,
        total_size_bytes=_optional_int(_get_first_value(raw, ["total_size", "size"])),
        downloaded_bytes=_optional_int(_get_value(raw, "downloaded")),
        uploaded_bytes=_optional_int(_get_value(raw, "uploaded")),
        download_speed_bps=summary.download_speed_bps,
        upload_speed_bps=summary.upload_speed_bps,
        eta_seconds=summary.eta_seconds,
        ratio=_optional_float(_get_value(raw, "ratio")),
        peers=_optional_int(_get_first_value(raw, ["num_leechs", "peers"])),
        seeds=_optional_int(_get_first_value(raw, ["num_seeds", "seeds"])),
        category=_optional_str(_get_value(raw, "category")),
        tags=tags,
        save_path=_optional_str(_get_value(raw, "save_path")),
        added_at=summary.added_at,
        completed_at=completed_at,
        automatic_management=_optional_bool(_get_first_value(raw, ["auto_tmm", "autoTMM"])),
        upload_limit_bps=_optional_int(_get_first_value(raw, ["up_limit", "upLimit"])),
    )


def _extract_hash_from_add_response(response: Any) -> str | None:
    candidates = [
        _get_value(response, "hash"),
        _get_value(response, "torrent_hash"),
        _get_value(response, "torrent_hashes"),
    ]
    for candidate in candidates:
        if isinstance(candidate, str) and len(candidate) in {32, 40}:
            return candidate
        if isinstance(candidate, list) and candidate:
            first = candidate[0]
            if isinstance(first, str) and len(first) in {32, 40}:
                return first
    return None


def _failed_result(input_fingerprint: str, error: QBittorrentError) -> AddDownloadItemResult:
    return AddDownloadItemResult(
        input_fingerprint=input_fingerprint,
        torrent_hash=None,
        status=AddDownloadStatus.FAILED,
        error_code=error.code,
        error_summary=error.safe_message,
    )


def _get_first_value(raw: Any, names: list[str]) -> Any:
    for name in names:
        value = _get_value(raw, name)
        if value is not None:
            return value
    return None


def _get_value(raw: Any, name: str, default: Any = None) -> Any:
    if isinstance(raw, Mapping):
        return raw.get(name, default)
    return getattr(raw, name, default)


def _get_mapping_value(raw: Any, name: str, default: Any = None) -> Any:
    if isinstance(raw, Mapping):
        return raw.get(name, default)
    return default


def _timestamp_to_utc(value: Any) -> datetime | None:
    timestamp = _optional_int(value)
    if timestamp is None or timestamp <= 0:
        return None
    return datetime.fromtimestamp(timestamp, UTC)


def _optional_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    return _as_int(value, default=0)


def _as_int(value: Any, *, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _optional_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    return _as_float(value, default=0.0)


def _as_float(value: Any, *, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _optional_bool(value: Any) -> bool | None:
    if value is None:
        return None
    return bool(value)


def _optional_str(value: Any) -> str | None:
    if value is None or value == "":
        return None
    return str(value)


def _parse_tags(value: Any) -> list[str]:
    if value is None or value == "":
        return []
    if isinstance(value, list):
        return [str(item) for item in value]
    return [tag.strip() for tag in str(value).split(",") if tag.strip()]
