"""Scheduler jobs for completion notifications and retention deletes."""

from __future__ import annotations

from datetime import UTC, datetime

from qbit_telegram_controller.notifications import NotificationService
from qbit_telegram_controller.qbittorrent import (
    ConnectionState,
    QBittorrentError,
    QBittorrentService,
    TorrentListQuery,
    TorrentState,
)
from qbit_telegram_controller.storage import (
    AlertKey,
    DeleteReason,
    ManagedTorrentInstance,
    NotificationType,
    OperationResult,
    OperationType,
    StorageRepository,
)


class CompletionScanJob:
    """Detect newly completed managed torrents and send completion notifications."""

    def __init__(
        self,
        *,
        qbittorrent: QBittorrentService,
        repository: StorageRepository,
        notifications: NotificationService,
        retention_days: int = 14,
    ) -> None:
        self._qbittorrent = qbittorrent
        self._repository = repository
        self._notifications = notifications
        self._retention_days = retention_days

    async def run(self, *, now: datetime | None = None) -> None:
        observed_at = now or datetime.now(UTC)
        torrents = await self._qbittorrent.list_torrents(TorrentListQuery())
        completed = [
            torrent
            for torrent in torrents
            if torrent.progress >= 1.0
            or torrent.state in {TorrentState.SEEDING, TorrentState.COMPLETED}
        ]
        managed = await self._repository.list_active_instances_by_hashes(
            [torrent.torrent_hash for torrent in completed]
        )
        for summary in completed:
            instance = managed.get(summary.torrent_hash)
            if instance is None:
                continue
            detail = await self._qbittorrent.get_torrent_detail(summary.torrent_hash)
            completed_at = detail.completed_at or observed_at
            completed_instance = await self._repository.mark_instance_completed(
                instance.id,
                completed_at=completed_at,
                retention_days=self._retention_days,
            )
            await self._notifications.send_once(
                recipient_user_id=completed_instance.added_by_user_id,
                notification_type=NotificationType.COMPLETION,
                dedupe_key=f"completion:{completed_instance.id}",
                torrent_instance_id=completed_instance.id,
                text=_render_completion_notification(completed_instance),
                now=observed_at,
            )
            await self._repository.mark_instance_completion_notified(completed_instance.id)


class RetentionDeleteJob:
    """Delete due managed torrents according to their retention policy."""

    def __init__(
        self,
        *,
        qbittorrent: QBittorrentService,
        repository: StorageRepository,
        notifications: NotificationService,
        alert_recipient_user_ids: tuple[int, ...] = (),
    ) -> None:
        self._qbittorrent = qbittorrent
        self._repository = repository
        self._notifications = notifications
        self._alert_recipient_user_ids = alert_recipient_user_ids

    async def run(self, *, now: datetime | None = None) -> None:
        requested_at = now or datetime.now(UTC)
        due_instances = await self._repository.list_due_retention_instances(now=requested_at)
        for instance in due_instances:
            pending = await self._repository.mark_instance_delete_pending(instance.id)
            try:
                await self._qbittorrent.delete_torrent_with_files(pending.torrent_hash)
            except QBittorrentError as exc:
                await self._repository.mark_instance_auto_delete_failed(
                    pending.id,
                    error_summary=exc.safe_message,
                )
                await self._repository.record_operation_event(
                    operation_type=OperationType.AUTO_DELETE,
                    operation_result=OperationResult.FAILED,
                    torrent_instance_id=pending.id,
                    torrent_hash=pending.torrent_hash,
                    error_code=exc.code,
                    error_summary=exc.safe_message,
                )
                should_alert = await self._repository.record_scheduler_alert_failure(
                    alert_key=AlertKey.AUTO_DELETE_FAILURES,
                    error_summary=exc.safe_message,
                    now=requested_at,
                )
                if should_alert:
                    await _send_alert_to_recipients(
                        notifications=self._notifications,
                        recipient_user_ids=self._alert_recipient_user_ids,
                        notification_type=NotificationType.AUTO_DELETE_FAILURE_ALERT,
                        dedupe_prefix="alert:auto-delete",
                        text=f"Auto-delete failures reached threshold: {exc.safe_message}",
                        now=requested_at,
                    )
                continue
            deleted = await self._repository.mark_instance_deleted(
                pending.id,
                delete_reason=DeleteReason.RETENTION_EXPIRED,
                deleted_at=requested_at,
            )
            await self._repository.record_operation_event(
                operation_type=OperationType.AUTO_DELETE,
                operation_result=OperationResult.SUCCESS,
                torrent_instance_id=deleted.id,
                torrent_hash=deleted.torrent_hash,
            )
            await self._notifications.send_once(
                recipient_user_id=deleted.added_by_user_id,
                notification_type=NotificationType.AUTO_DELETE_SUCCESS,
                dedupe_key=f"auto-delete:{deleted.id}",
                torrent_instance_id=deleted.id,
                text=_render_auto_delete_notification(deleted),
                now=requested_at,
            )


class QBittorrentConnectionAlertJob:
    """Monitor qBittorrent availability and emit thresholded alerts."""

    def __init__(
        self,
        *,
        qbittorrent: QBittorrentService,
        repository: StorageRepository,
        notifications: NotificationService,
        alert_recipient_user_ids: tuple[int, ...],
    ) -> None:
        self._qbittorrent = qbittorrent
        self._repository = repository
        self._notifications = notifications
        self._alert_recipient_user_ids = alert_recipient_user_ids

    async def run(self, *, now: datetime | None = None) -> None:
        observed_at = now or datetime.now(UTC)
        try:
            status = await self._qbittorrent.check_connection()
            if status.state != ConnectionState.ONLINE:
                error_summary = status.safe_message or f"qBittorrent is {status.state.value}"
                await self._record_failure(error_summary=error_summary, observed_at=observed_at)
                return
        except QBittorrentError as exc:
            await self._record_failure(error_summary=exc.safe_message, observed_at=observed_at)
            return

        recovered = await self._repository.record_scheduler_alert_success(
            alert_key=AlertKey.QBITTORRENT_CONNECTION_FAILURES,
            now=observed_at,
        )
        if recovered:
            await _send_alert_to_recipients(
                notifications=self._notifications,
                recipient_user_ids=self._alert_recipient_user_ids,
                notification_type=NotificationType.QBITTORRENT_RECOVERED,
                dedupe_prefix="alert:qbit-recovered",
                text="qBittorrent connection recovered.",
                now=observed_at,
            )

    async def _record_failure(self, *, error_summary: str, observed_at: datetime) -> None:
        should_alert = await self._repository.record_scheduler_alert_failure(
            alert_key=AlertKey.QBITTORRENT_CONNECTION_FAILURES,
            error_summary=error_summary,
            now=observed_at,
        )
        if should_alert:
            await _send_alert_to_recipients(
                notifications=self._notifications,
                recipient_user_ids=self._alert_recipient_user_ids,
                notification_type=NotificationType.QBITTORRENT_UNAVAILABLE_ALERT,
                dedupe_prefix="alert:qbit-unavailable",
                text=f"qBittorrent unavailable: {error_summary}",
                now=observed_at,
            )


def _render_completion_notification(instance: ManagedTorrentInstance) -> str:
    lines = [
        "Torrent completed",
        f"Name: {instance.display_name or instance.torrent_hash[:12]}",
        f"Hash: {instance.torrent_hash[:8]}...{instance.torrent_hash[-6:]}",
        f"Retention: {instance.retention_policy}",
    ]
    if instance.scheduled_delete_at is not None:
        lines.append(f"Scheduled delete: {instance.scheduled_delete_at}")
    return "\n".join(lines)


def _render_auto_delete_notification(instance: ManagedTorrentInstance) -> str:
    return "\n".join(
        [
            "Torrent auto-deleted",
            f"Name: {instance.display_name or instance.torrent_hash[:12]}",
            f"Hash: {instance.torrent_hash[:8]}...{instance.torrent_hash[-6:]}",
        ]
    )


async def _send_alert_to_recipients(
    *,
    notifications: NotificationService,
    recipient_user_ids: tuple[int, ...],
    notification_type: NotificationType,
    dedupe_prefix: str,
    text: str,
    now: datetime,
) -> None:
    for recipient_user_id in recipient_user_ids:
        await notifications.send_once(
            recipient_user_id=recipient_user_id,
            notification_type=notification_type,
            dedupe_key=f"{dedupe_prefix}:{recipient_user_id}:{now.isoformat()}",
            text=text,
            now=now,
        )
