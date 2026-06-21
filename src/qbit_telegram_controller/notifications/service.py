"""Notification delivery service for scheduler jobs."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Protocol

from qbit_telegram_controller.storage import NotificationType, StorageRepository

NOTIFICATION_RETRY_DELAY = timedelta(minutes=1)


class NotificationSendError(RuntimeError):
    """Raised when a notification transport cannot deliver a message."""


class NotificationTransport(Protocol):
    async def send_message(self, *, user_id: int, text: str) -> None:
        """Send one Telegram message to a user."""


@dataclass(frozen=True, slots=True)
class SentNotification:
    user_id: int
    text: str


class InMemoryNotificationTransport:
    """Test transport that records delivered notifications."""

    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.sent: list[SentNotification] = []

    async def send_message(self, *, user_id: int, text: str) -> None:
        if self.fail:
            raise NotificationSendError("notification transport failed")
        self.sent.append(SentNotification(user_id=user_id, text=text))


class NotificationService:
    """Create deduped notification records and deliver them once."""

    def __init__(
        self,
        *,
        repository: StorageRepository,
        transport: NotificationTransport,
    ) -> None:
        self._repository = repository
        self._transport = transport

    async def send_once(
        self,
        *,
        recipient_user_id: int,
        notification_type: NotificationType,
        dedupe_key: str,
        text: str,
        torrent_instance_id: int | None = None,
        now: datetime | None = None,
    ) -> None:
        requested_at = now or datetime.now(UTC)
        delivery = await self._repository.create_notification_delivery(
            recipient_user_id=recipient_user_id,
            notification_type=notification_type,
            dedupe_key=dedupe_key,
            torrent_instance_id=torrent_instance_id,
        )
        if delivery.sent_at is not None:
            return
        try:
            await self._transport.send_message(user_id=recipient_user_id, text=text)
        except NotificationSendError as exc:
            await self._repository.mark_notification_failed(
                delivery.id,
                error_summary=str(exc),
                next_retry_at=requested_at + NOTIFICATION_RETRY_DELAY,
            )
            return
        await self._repository.mark_notification_sent(delivery.id, sent_at=requested_at)
