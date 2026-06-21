"""Application use cases for torrent lifecycle operations."""

from __future__ import annotations

import base64
import binascii
import json
import secrets
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from qbit_telegram_controller.qbittorrent import (
    AddDownloadRequest,
    AddDownloadStatus,
    DownloadInputType,
    NormalizedDownloadInput,
    QBittorrentService,
    TorrentListQuery,
    TorrentState,
    normalize_text_download_inputs,
    normalize_torrent_file,
)
from qbit_telegram_controller.rendering import (
    AddItemView,
    AddResultView,
    StatusView,
    TorrentDetailView,
    TorrentListItemView,
    TorrentListView,
)
from qbit_telegram_controller.storage import (
    CallbackType,
    DeleteReason,
    InputSourceType,
    OperationResult,
    OperationType,
    RetentionPolicy,
    StorageRepository,
)

PAGE_SIZE = 5
DELETE_CONFIRMATION_TTL = timedelta(minutes=5)
PAGE_TOKEN_TTL = timedelta(minutes=30)
AUTO_REFRESH_TOKEN_TTL = timedelta(seconds=60)
CONTROL_TOKEN_TTL = timedelta(minutes=5)
RETENTION_SELECT_TOKEN_TTL = timedelta(minutes=15)


class ApplicationError(RuntimeError):
    """Raised when an application use case cannot be completed."""


@dataclass(frozen=True, slots=True)
class DeleteConfirmation:
    token: str
    torrent_hash: str
    expires_at: datetime


@dataclass(frozen=True, slots=True)
class DeleteResult:
    torrent_hash: str | None
    operation_result: str
    message: str | None = None


class TorrentApplicationService:
    """Use-case orchestration over qBittorrent service and SQLite storage."""

    def __init__(
        self,
        *,
        qbittorrent: QBittorrentService,
        repository: StorageRepository,
        default_upload_limit_bps: int = 102400,
        retention_days: int = 14,
    ) -> None:
        self._qbittorrent = qbittorrent
        self._repository = repository
        self._default_upload_limit_bps = default_upload_limit_bps
        self._retention_days = retention_days

    async def add_downloads(
        self,
        *,
        user_id: int,
        inputs: list[NormalizedDownloadInput],
        retention_policy: RetentionPolicy,
    ) -> AddResultView:
        views: list[AddItemView] = []
        for item in inputs:
            existing = None
            if item.btih is not None:
                existing = await self._repository.get_active_instance_by_hash(item.btih)
            if existing is not None:
                views.append(
                    AddItemView(
                        input_fingerprint=item.safe_fingerprint,
                        torrent_hash=existing.torrent_hash,
                        status=AddDownloadStatus.DUPLICATE.value,
                        name=existing.display_name,
                    )
                )
                continue

            instance_id: int | None = None
            if item.btih is not None:
                instance = await self._repository.record_add_intent(
                    torrent_hash=item.btih,
                    added_by_user_id=user_id,
                    input_source_type=_to_storage_input_type(item.source_type.value),
                    input_fingerprint=item.safe_fingerprint,
                    retention_policy=retention_policy,
                    display_name=item.display_label,
                )
                instance_id = instance.id

            batch = await self._qbittorrent.add_download(
                AddDownloadRequest(
                    items=[item],
                    upload_limit_bps=self._default_upload_limit_bps,
                )
            )
            result = batch.results[0]
            if result.status == AddDownloadStatus.ADDED and result.torrent_hash is not None:
                if instance_id is None:
                    instance = await self._repository.record_add_intent(
                        torrent_hash=result.torrent_hash,
                        added_by_user_id=user_id,
                        input_source_type=_to_storage_input_type(item.source_type.value),
                        input_fingerprint=item.safe_fingerprint,
                        retention_policy=retention_policy,
                        display_name=result.name or item.display_label,
                    )
                    instance_id = instance.id
                await self._repository.mark_instance_active(instance_id)
            elif instance_id is not None:
                await self._repository.mark_instance_add_failed(
                    instance_id,
                    error_summary=result.error_summary,
                )

            views.append(
                AddItemView(
                    input_fingerprint=result.input_fingerprint,
                    torrent_hash=result.torrent_hash,
                    status=result.status.value,
                    name=result.name,
                    error_summary=result.error_summary,
                )
            )

        return AddResultView(
            items=views,
            success_count=sum(item.status == AddDownloadStatus.ADDED.value for item in views),
            duplicate_count=sum(item.status == AddDownloadStatus.DUPLICATE.value for item in views),
            failure_count=sum(item.status == AddDownloadStatus.FAILED.value for item in views),
        )

    def prepare_text_downloads(self, text: str) -> list[NormalizedDownloadInput]:
        return normalize_text_download_inputs(text)

    def prepare_torrent_file_download(
        self,
        *,
        filename: str,
        content: bytes,
    ) -> NormalizedDownloadInput:
        return normalize_torrent_file(filename, content)

    def pack_download_inputs(self, inputs: list[NormalizedDownloadInput]) -> list[dict[str, Any]]:
        return [_pack_download_input(item) for item in inputs]

    def unpack_download_inputs(self, value: Any) -> list[NormalizedDownloadInput]:
        if not isinstance(value, list):
            raise ApplicationError("add token context is invalid")
        try:
            return [_unpack_download_input(item) for item in value]
        except (KeyError, TypeError, ValueError, binascii.Error) as exc:
            raise ApplicationError("add token context is invalid") from exc

    async def get_status(self, *, user_id: int) -> StatusView:
        status = await self._qbittorrent.get_global_status()
        await self._repository.record_operation_event(
            operation_type=OperationType.STATUS_VIEW,
            operation_result=OperationResult.SUCCESS,
            actor_user_id=user_id,
        )
        return StatusView(
            online=status.online,
            version=status.version,
            total_torrents=status.total_torrents,
            downloading_count=status.downloading_count,
            seeding_count=status.seeding_count,
            paused_count=status.paused_count,
            error_count=status.error_count,
            download_speed_bps=status.download_speed_bps,
            upload_speed_bps=status.upload_speed_bps,
            free_space_bytes=status.free_space_bytes,
            dht_nodes=status.dht_nodes,
        )

    async def list_torrents(
        self,
        *,
        user_id: int,
        page: int = 1,
        downloading_only: bool = False,
    ) -> TorrentListView:
        query = TorrentListQuery(TorrentState.DOWNLOADING if downloading_only else None)
        torrents = await self._qbittorrent.list_torrents(query)
        managed = await self._repository.list_active_instances_by_hashes(
            [torrent.torrent_hash for torrent in torrents]
        )
        total_items = len(torrents)
        total_pages = max(1, (total_items + PAGE_SIZE - 1) // PAGE_SIZE)
        safe_page = min(max(page, 1), total_pages)
        start = (safe_page - 1) * PAGE_SIZE
        page_items = torrents[start : start + PAGE_SIZE]
        await self._repository.record_operation_event(
            operation_type=OperationType.LIST_VIEW,
            operation_result=OperationResult.SUCCESS,
            actor_user_id=user_id,
        )
        return TorrentListView(
            items=[
                TorrentListItemView(
                    torrent_hash=torrent.torrent_hash,
                    name=torrent.name,
                    progress=torrent.progress,
                    state=torrent.state.value,
                    download_speed_bps=torrent.download_speed_bps,
                    upload_speed_bps=torrent.upload_speed_bps,
                    eta_seconds=torrent.eta_seconds,
                    is_managed=torrent.torrent_hash in managed,
                )
                for torrent in page_items
            ],
            page=safe_page,
            total_pages=total_pages,
            page_size=PAGE_SIZE,
            total_items=total_items,
        )

    async def get_detail(self, *, user_id: int, torrent_hash: str) -> TorrentDetailView:
        detail = await self._qbittorrent.get_torrent_detail(torrent_hash)
        managed = await self._repository.get_active_instance_by_hash(detail.torrent_hash)
        await self._repository.record_operation_event(
            operation_type=OperationType.DETAIL_VIEW,
            operation_result=OperationResult.SUCCESS,
            torrent_instance_id=managed.id if managed else None,
            torrent_hash=detail.torrent_hash,
            actor_user_id=user_id,
        )
        return TorrentDetailView(
            torrent_hash=detail.torrent_hash,
            name=detail.name,
            state=detail.state.value,
            progress=detail.progress,
            total_size_bytes=detail.total_size_bytes,
            downloaded_bytes=detail.downloaded_bytes,
            uploaded_bytes=detail.uploaded_bytes,
            download_speed_bps=detail.download_speed_bps,
            upload_speed_bps=detail.upload_speed_bps,
            eta_seconds=detail.eta_seconds,
            ratio=detail.ratio,
            peers=detail.peers,
            seeds=detail.seeds,
            category=detail.category,
            tags=detail.tags,
            save_path=detail.save_path,
            added_at=detail.added_at,
            completed_at=detail.completed_at,
            automatic_management=detail.automatic_management,
            upload_limit_bps=detail.upload_limit_bps,
            is_managed=managed is not None,
            retention_policy=managed.retention_policy if managed else None,
            scheduled_delete_at=managed.scheduled_delete_at if managed else None,
            instance_id=managed.id if managed else None,
        )

    async def create_callback_token(
        self,
        *,
        user_id: int,
        callback_type: CallbackType,
        context: Mapping[str, Any],
        torrent_hash: str | None = None,
        torrent_instance_id: int | None = None,
        now: datetime | None = None,
    ) -> str:
        created_at = now or datetime.now(UTC)
        token = secrets.token_urlsafe(16)
        await self._repository.create_interaction_token(
            token=token,
            callback_type=callback_type,
            created_by_user_id=user_id,
            context_json=json.dumps(dict(context), sort_keys=True, separators=(",", ":")),
            expires_at=created_at + _callback_ttl(callback_type),
            torrent_instance_id=torrent_instance_id,
            torrent_hash=torrent_hash,
        )
        return token

    async def resolve_callback_token(
        self,
        *,
        user_id: int,
        token: str,
        callback_type: CallbackType,
        now: datetime | None = None,
    ) -> dict[str, Any] | None:
        interaction = await self._repository.get_valid_interaction_token(
            token,
            callback_type=callback_type,
            created_by_user_id=user_id,
            now=now or datetime.now(UTC),
        )
        if interaction is None:
            operation_type = _operation_type_for_callback(callback_type)
            if operation_type is not None:
                await self._repository.record_operation_event(
                    operation_type=operation_type,
                    operation_result=OperationResult.FAILED,
                    actor_user_id=user_id,
                    error_code="CALLBACK_EXPIRED",
                    error_summary="callback token expired or invalid",
                )
            return None
        raw_context = json.loads(interaction.context_json)
        if not isinstance(raw_context, dict):
            return {}
        return {str(key): value for key, value in raw_context.items()}

    async def pause_torrent(self, *, user_id: int, torrent_hash: str) -> None:
        result = await self._qbittorrent.pause_torrent(torrent_hash)
        managed = await self._repository.get_active_instance_by_hash(result.torrent_hash)
        await self._repository.record_operation_event(
            operation_type=OperationType.PAUSE,
            operation_result=OperationResult.SUCCESS,
            torrent_instance_id=managed.id if managed else None,
            torrent_hash=result.torrent_hash,
            actor_user_id=user_id,
        )

    async def resume_torrent(self, *, user_id: int, torrent_hash: str) -> None:
        result = await self._qbittorrent.resume_torrent(torrent_hash)
        managed = await self._repository.get_active_instance_by_hash(result.torrent_hash)
        await self._repository.record_operation_event(
            operation_type=OperationType.RESUME,
            operation_result=OperationResult.SUCCESS,
            torrent_instance_id=managed.id if managed else None,
            torrent_hash=result.torrent_hash,
            actor_user_id=user_id,
        )

    async def request_delete_confirmation(
        self,
        *,
        user_id: int,
        torrent_hash: str,
        now: datetime | None = None,
    ) -> DeleteConfirmation:
        requested_at = now or datetime.now(UTC)
        expires_at = requested_at + DELETE_CONFIRMATION_TTL
        managed = await self._repository.get_active_instance_by_hash(torrent_hash)
        token = secrets.token_urlsafe(16)
        await self._repository.create_interaction_token(
            token=token,
            callback_type=CallbackType.DELETE_CONFIRM,
            created_by_user_id=user_id,
            context_json=json.dumps({"torrent_hash": torrent_hash.lower()}),
            expires_at=expires_at,
            torrent_instance_id=managed.id if managed else None,
            torrent_hash=torrent_hash,
        )
        return DeleteConfirmation(
            token=token,
            torrent_hash=torrent_hash.lower(),
            expires_at=expires_at,
        )

    async def confirm_delete(
        self,
        *,
        user_id: int,
        token: str,
        now: datetime | None = None,
    ) -> DeleteResult:
        consumed = await self._repository.consume_interaction_token(
            token,
            now=now or datetime.now(UTC),
            created_by_user_id=user_id,
        )
        if consumed is None:
            return DeleteResult(torrent_hash=None, operation_result="EXPIRED")
        context = json.loads(consumed.context_json)
        torrent_hash = str(context["torrent_hash"]).lower()
        result = await self._qbittorrent.delete_torrent_with_files(torrent_hash)
        managed = await self._repository.get_active_instance_by_hash(torrent_hash)
        if managed is not None:
            await self._repository.mark_instance_deleted(
                managed.id,
                delete_reason=DeleteReason.USER_REQUESTED,
            )
        await self._repository.record_operation_event(
            operation_type=OperationType.DELETE_WITH_FILES,
            operation_result=OperationResult.SUCCESS,
            torrent_instance_id=managed.id if managed else None,
            torrent_hash=torrent_hash,
            actor_user_id=user_id,
        )
        return DeleteResult(torrent_hash=torrent_hash, operation_result=result.operation_result)

    async def update_retention_policy(
        self,
        *,
        user_id: int,
        torrent_hash: str,
        retention_policy: RetentionPolicy,
    ) -> TorrentDetailView:
        managed = await self._repository.get_active_instance_by_hash(torrent_hash)
        if managed is None:
            raise ApplicationError("external torrent retention policy cannot be changed")
        await self._repository.set_retention_policy(
            managed.id,
            retention_policy=retention_policy,
            retention_days=self._retention_days,
        )
        await self._repository.record_operation_event(
            operation_type=OperationType.CHANGE_RETENTION,
            operation_result=OperationResult.SUCCESS,
            torrent_instance_id=managed.id,
            torrent_hash=managed.torrent_hash,
            actor_user_id=user_id,
        )
        return await self.get_detail(user_id=user_id, torrent_hash=torrent_hash)


def _to_storage_input_type(source_type: str) -> InputSourceType:
    return InputSourceType(source_type)


def _callback_ttl(callback_type: CallbackType) -> timedelta:
    if callback_type in {
        CallbackType.PAGE,
        CallbackType.DETAIL,
        CallbackType.REFRESH,
        CallbackType.BACK,
    }:
        return PAGE_TOKEN_TTL
    if callback_type in {CallbackType.AUTO_REFRESH_START, CallbackType.AUTO_REFRESH_STOP}:
        return AUTO_REFRESH_TOKEN_TTL
    if callback_type == CallbackType.RETENTION_SELECT:
        return RETENTION_SELECT_TOKEN_TTL
    return CONTROL_TOKEN_TTL


def _operation_type_for_callback(callback_type: CallbackType) -> OperationType | None:
    if callback_type in {CallbackType.PAGE, CallbackType.BACK}:
        return OperationType.LIST_VIEW
    if callback_type in {
        CallbackType.DETAIL,
        CallbackType.REFRESH,
        CallbackType.AUTO_REFRESH_START,
        CallbackType.AUTO_REFRESH_STOP,
    }:
        return OperationType.DETAIL_VIEW
    return None


def _pack_download_input(item: NormalizedDownloadInput) -> dict[str, Any]:
    packed: dict[str, Any] = {
        "source_type": item.source_type.value,
        "btih": item.btih,
        "safe_fingerprint": item.safe_fingerprint,
        "display_label": item.display_label,
        "size_bytes": item.size_bytes,
        "is_hybrid": item.is_hybrid,
        "is_pure_v2": item.is_pure_v2,
    }
    if item.source_type == DownloadInputType.TORRENT_URL:
        packed["canonical_uri"] = item.canonical_uri
    if item.payload is not None:
        packed["payload_b64"] = base64.b64encode(item.payload).decode("ascii")
    return packed


def _unpack_download_input(value: Any) -> NormalizedDownloadInput:
    if not isinstance(value, dict):
        raise ApplicationError("add token input is invalid")
    source_type = DownloadInputType(str(value["source_type"]))
    btih_value = value.get("btih")
    btih = str(btih_value) if btih_value is not None else None
    safe_fingerprint = str(value["safe_fingerprint"])
    canonical_uri = _packed_canonical_uri(source_type, value, btih, safe_fingerprint)
    payload_b64 = value.get("payload_b64")
    payload = (
        base64.b64decode(payload_b64.encode("ascii"))
        if isinstance(payload_b64, str)
        else None
    )
    size_bytes_value = value.get("size_bytes")
    return NormalizedDownloadInput(
        source_type=source_type,
        canonical_uri=canonical_uri,
        btih=btih,
        safe_fingerprint=safe_fingerprint,
        display_label=str(value["display_label"]),
        size_bytes=size_bytes_value if isinstance(size_bytes_value, int) else None,
        is_hybrid=bool(value.get("is_hybrid", False)),
        is_pure_v2=bool(value.get("is_pure_v2", False)),
        payload=payload,
    )


def _packed_canonical_uri(
    source_type: DownloadInputType,
    value: dict[Any, Any],
    btih: str | None,
    safe_fingerprint: str,
) -> str:
    if source_type == DownloadInputType.TORRENT_URL:
        return str(value["canonical_uri"])
    if source_type == DownloadInputType.TORRENT_FILE:
        return f"torrent-file:{safe_fingerprint}"
    if btih is None:
        raise ApplicationError("add token input is missing hash")
    return f"magnet:?xt=urn:btih:{btih}"
