"""Repository operations and recovery queries for SQLite storage."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from .enums import (
    AlertKey,
    AlertStatus,
    CallbackType,
    DeleteReason,
    DeliveryStatus,
    InputSourceType,
    LifecycleStatus,
    NotificationType,
    OperationResult,
    OperationType,
    RetentionPolicy,
)
from .models import (
    InteractionToken,
    ManagedTorrentInstance,
    NotificationDelivery,
    OperationEvent,
    SchedulerAlertState,
)
from .time import calculate_scheduled_delete_at, to_utc_iso, utc_now, utc_now_iso


class StorageRepository:
    """Transaction-scoped storage operations used by application services."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def check_database(self) -> bool:
        async with self._session_factory() as session:
            await session.execute(select(1))
            return True

    async def record_add_intent(
        self,
        *,
        torrent_hash: str,
        added_by_user_id: int,
        input_source_type: InputSourceType,
        input_fingerprint: str,
        retention_policy: RetentionPolicy,
        display_name: str | None = None,
    ) -> ManagedTorrentInstance:
        """Create an ADD_PENDING instance and matching ADD event atomically."""

        async with self._session_factory() as session, session.begin():
            instance = ManagedTorrentInstance(
                torrent_hash=torrent_hash.lower(),
                display_name=display_name,
                added_by_user_id=added_by_user_id,
                input_source_type=input_source_type.value,
                input_fingerprint=input_fingerprint,
                retention_policy=retention_policy.value,
                lifecycle_status=LifecycleStatus.ADD_PENDING.value,
            )
            session.add(instance)
            await session.flush()
            event = OperationEvent(
                torrent_instance_id=instance.id,
                torrent_hash=instance.torrent_hash,
                actor_user_id=added_by_user_id,
                operation_type=OperationType.ADD.value,
                operation_result=OperationResult.SUCCESS.value,
            )
            session.add(event)
            await session.flush()
            return instance

    async def record_operation_event(
        self,
        *,
        operation_type: OperationType,
        operation_result: OperationResult,
        torrent_instance_id: int | None = None,
        torrent_hash: str | None = None,
        actor_user_id: int | None = None,
        error_code: str | None = None,
        error_summary: str | None = None,
        metadata_json: str | None = None,
    ) -> OperationEvent:
        async with self._session_factory() as session, session.begin():
            event = OperationEvent(
                torrent_instance_id=torrent_instance_id,
                torrent_hash=torrent_hash.lower() if torrent_hash else None,
                actor_user_id=actor_user_id,
                operation_type=operation_type.value,
                operation_result=operation_result.value,
                error_code=error_code,
                error_summary=error_summary,
                metadata_json=metadata_json,
            )
            session.add(event)
            await session.flush()
            return event

    async def mark_instance_active(self, instance_id: int) -> ManagedTorrentInstance:
        async with self._session_factory() as session, session.begin():
            instance = await session.get_one(ManagedTorrentInstance, instance_id)
            instance.lifecycle_status = LifecycleStatus.ACTIVE.value
            instance.updated_at = utc_now_iso()
            return instance

    async def mark_instance_add_failed(
        self,
        instance_id: int,
        *,
        error_summary: str | None = None,
    ) -> ManagedTorrentInstance:
        async with self._session_factory() as session, session.begin():
            instance = await session.get_one(ManagedTorrentInstance, instance_id)
            instance.lifecycle_status = LifecycleStatus.ADD_FAILED.value
            instance.last_error_summary = error_summary
            instance.updated_at = utc_now_iso()
            return instance

    async def mark_instance_completed(
        self,
        instance_id: int,
        *,
        completed_at: datetime,
        retention_days: int,
    ) -> ManagedTorrentInstance:
        async with self._session_factory() as session, session.begin():
            instance = await session.get_one(ManagedTorrentInstance, instance_id)
            if instance.completed_at is None:
                instance.completed_at = to_utc_iso(completed_at)
                should_schedule_delete = (
                    instance.retention_policy
                    == RetentionPolicy.DELETE_14_DAYS_AFTER_COMPLETION.value
                )
                if should_schedule_delete:
                    instance.scheduled_delete_at = calculate_scheduled_delete_at(
                        completed_at,
                        retention_days,
                    )
            instance.lifecycle_status = LifecycleStatus.COMPLETED.value
            instance.updated_at = utc_now_iso()
            return instance

    async def mark_instance_completion_notified(
        self,
        instance_id: int,
    ) -> ManagedTorrentInstance:
        async with self._session_factory() as session, session.begin():
            instance = await session.get_one(ManagedTorrentInstance, instance_id)
            instance.completion_notified = 1
            instance.updated_at = utc_now_iso()
            return instance

    async def mark_instance_deleted(
        self,
        instance_id: int,
        *,
        delete_reason: DeleteReason,
        deleted_at: datetime | None = None,
    ) -> ManagedTorrentInstance:
        async with self._session_factory() as session, session.begin():
            instance = await session.get_one(ManagedTorrentInstance, instance_id)
            instance.lifecycle_status = LifecycleStatus.DELETED.value
            instance.deleted_at = to_utc_iso(deleted_at or utc_now())
            instance.delete_reason = delete_reason.value
            instance.updated_at = utc_now_iso()
            return instance

    async def mark_instance_delete_pending(self, instance_id: int) -> ManagedTorrentInstance:
        async with self._session_factory() as session, session.begin():
            instance = await session.get_one(ManagedTorrentInstance, instance_id)
            instance.lifecycle_status = LifecycleStatus.DELETE_PENDING.value
            instance.updated_at = utc_now_iso()
            return instance

    async def mark_instance_auto_delete_failed(
        self,
        instance_id: int,
        *,
        error_summary: str,
    ) -> ManagedTorrentInstance:
        async with self._session_factory() as session, session.begin():
            instance = await session.get_one(ManagedTorrentInstance, instance_id)
            instance.lifecycle_status = LifecycleStatus.COMPLETED.value
            instance.auto_delete_failure_count += 1
            instance.last_error_summary = error_summary
            instance.updated_at = utc_now_iso()
            return instance

    async def set_retention_policy(
        self,
        instance_id: int,
        *,
        retention_policy: RetentionPolicy,
        retention_days: int,
    ) -> ManagedTorrentInstance:
        async with self._session_factory() as session, session.begin():
            instance = await session.get_one(ManagedTorrentInstance, instance_id)
            instance.retention_policy = retention_policy.value
            if retention_policy == RetentionPolicy.KEEP_FOREVER:
                instance.scheduled_delete_at = None
            elif instance.completed_at is not None:
                completed_at = datetime.fromisoformat(instance.completed_at.replace("Z", "+00:00"))
                instance.scheduled_delete_at = calculate_scheduled_delete_at(
                    completed_at,
                    retention_days,
                )
            instance.updated_at = utc_now_iso()
            return instance

    async def get_active_instance_by_hash(
        self,
        torrent_hash: str,
    ) -> ManagedTorrentInstance | None:
        async with self._session_factory() as session:
            instance = await session.scalar(
                select(ManagedTorrentInstance).where(
                    ManagedTorrentInstance.torrent_hash == torrent_hash.lower(),
                    ManagedTorrentInstance.lifecycle_status.in_(
                        [
                            LifecycleStatus.ADD_PENDING.value,
                            LifecycleStatus.ACTIVE.value,
                            LifecycleStatus.COMPLETED.value,
                            LifecycleStatus.DELETE_PENDING.value,
                        ]
                    ),
                )
            )
            return instance

    async def list_active_instances_by_hashes(
        self,
        torrent_hashes: list[str],
    ) -> dict[str, ManagedTorrentInstance]:
        if not torrent_hashes:
            return {}
        normalized_hashes = [torrent_hash.lower() for torrent_hash in torrent_hashes]
        async with self._session_factory() as session:
            result = await session.scalars(
                select(ManagedTorrentInstance).where(
                    ManagedTorrentInstance.torrent_hash.in_(normalized_hashes),
                    ManagedTorrentInstance.lifecycle_status.in_(
                        [
                            LifecycleStatus.ADD_PENDING.value,
                            LifecycleStatus.ACTIVE.value,
                            LifecycleStatus.COMPLETED.value,
                            LifecycleStatus.DELETE_PENDING.value,
                        ]
                    ),
                )
            )
            return {instance.torrent_hash: instance for instance in result.all()}

    async def create_notification_delivery(
        self,
        *,
        recipient_user_id: int,
        notification_type: NotificationType,
        dedupe_key: str,
        torrent_instance_id: int | None = None,
        alert_key: str | None = None,
    ) -> NotificationDelivery:
        """Create or return a notification by its dedupe key."""

        async with self._session_factory() as session, session.begin():
            existing = await session.scalar(
                select(NotificationDelivery).where(NotificationDelivery.dedupe_key == dedupe_key)
            )
            if existing is not None:
                return existing
            delivery = NotificationDelivery(
                torrent_instance_id=torrent_instance_id,
                alert_key=alert_key,
                recipient_user_id=recipient_user_id,
                notification_type=notification_type.value,
                delivery_status=DeliveryStatus.PENDING.value,
                dedupe_key=dedupe_key,
            )
            session.add(delivery)
            await session.flush()
            return delivery

    async def mark_notification_sent(
        self,
        delivery_id: int,
        *,
        sent_at: datetime,
    ) -> NotificationDelivery:
        async with self._session_factory() as session, session.begin():
            delivery = await session.get_one(NotificationDelivery, delivery_id)
            delivery.delivery_status = DeliveryStatus.SENT.value
            delivery.sent_at = to_utc_iso(sent_at)
            delivery.updated_at = utc_now_iso()
            return delivery

    async def mark_notification_failed(
        self,
        delivery_id: int,
        *,
        error_summary: str,
        next_retry_at: datetime,
    ) -> NotificationDelivery:
        async with self._session_factory() as session, session.begin():
            delivery = await session.get_one(NotificationDelivery, delivery_id)
            delivery.delivery_status = DeliveryStatus.FAILED.value
            delivery.attempt_count += 1
            delivery.last_error_summary = error_summary
            delivery.next_retry_at = to_utc_iso(next_retry_at)
            delivery.updated_at = utc_now_iso()
            return delivery

    async def create_interaction_token(
        self,
        *,
        token: str,
        callback_type: CallbackType,
        created_by_user_id: int,
        context_json: str,
        expires_at: datetime,
        torrent_instance_id: int | None = None,
        torrent_hash: str | None = None,
    ) -> InteractionToken:
        async with self._session_factory() as session, session.begin():
            interaction = InteractionToken(
                token=token,
                callback_type=callback_type.value,
                created_by_user_id=created_by_user_id,
                torrent_instance_id=torrent_instance_id,
                torrent_hash=torrent_hash.lower() if torrent_hash else None,
                context_json=context_json,
                expires_at=to_utc_iso(expires_at),
            )
            session.add(interaction)
            await session.flush()
            return interaction

    async def consume_interaction_token(
        self,
        token: str,
        *,
        now: datetime,
        created_by_user_id: int | None = None,
    ) -> InteractionToken | None:
        """Consume a valid token once; return None if absent, expired, or consumed."""

        now_iso = to_utc_iso(now)
        async with self._session_factory() as session, session.begin():
            conditions = [InteractionToken.token == token]
            if created_by_user_id is not None:
                conditions.append(InteractionToken.created_by_user_id == created_by_user_id)
            interaction = await session.scalar(
                select(InteractionToken).where(*conditions)
            )
            if (
                interaction is None
                or interaction.consumed_at is not None
                or interaction.expires_at <= now_iso
            ):
                return None
            interaction.consumed_at = now_iso
            return interaction

    async def get_valid_interaction_token(
        self,
        token: str,
        *,
        callback_type: CallbackType,
        created_by_user_id: int,
        now: datetime,
    ) -> InteractionToken | None:
        """Return a valid non-consumed token without consuming it."""

        now_iso = to_utc_iso(now)
        async with self._session_factory() as session:
            interaction = await session.scalar(
                select(InteractionToken).where(
                    InteractionToken.token == token,
                    InteractionToken.callback_type == callback_type.value,
                    InteractionToken.created_by_user_id == created_by_user_id,
                )
            )
            if (
                interaction is None
                or interaction.consumed_at is not None
                or interaction.expires_at <= now_iso
            ):
                return None
            return interaction

    async def list_add_pending_instances(self) -> Sequence[ManagedTorrentInstance]:
        async with self._session_factory() as session:
            result = await session.scalars(
                select(ManagedTorrentInstance)
                .where(ManagedTorrentInstance.lifecycle_status == LifecycleStatus.ADD_PENDING.value)
                .order_by(ManagedTorrentInstance.id)
            )
            return result.all()

    async def list_delete_pending_instances(self) -> Sequence[ManagedTorrentInstance]:
        async with self._session_factory() as session:
            result = await session.scalars(
                select(ManagedTorrentInstance)
                .where(
                    ManagedTorrentInstance.lifecycle_status == LifecycleStatus.DELETE_PENDING.value
                )
                .order_by(ManagedTorrentInstance.id)
            )
            return result.all()

    async def list_due_retention_instances(
        self,
        *,
        now: datetime,
    ) -> Sequence[ManagedTorrentInstance]:
        now_iso = to_utc_iso(now)
        async with self._session_factory() as session:
            result = await session.scalars(
                select(ManagedTorrentInstance)
                .where(
                    ManagedTorrentInstance.retention_policy
                    == RetentionPolicy.DELETE_14_DAYS_AFTER_COMPLETION.value,
                    ManagedTorrentInstance.scheduled_delete_at.is_not(None),
                    ManagedTorrentInstance.scheduled_delete_at <= now_iso,
                    ManagedTorrentInstance.lifecycle_status.in_(
                        [
                            LifecycleStatus.COMPLETED.value,
                            LifecycleStatus.DELETE_PENDING.value,
                        ]
                    ),
                )
                .order_by(ManagedTorrentInstance.scheduled_delete_at, ManagedTorrentInstance.id)
            )
            return result.all()

    async def list_due_notifications(
        self,
        *,
        now: datetime,
    ) -> Sequence[NotificationDelivery]:
        now_iso = to_utc_iso(now)
        async with self._session_factory() as session:
            result = await session.scalars(
                select(NotificationDelivery)
                .where(
                    NotificationDelivery.delivery_status.in_(
                        [DeliveryStatus.PENDING.value, DeliveryStatus.FAILED.value]
                    ),
                    (NotificationDelivery.next_retry_at.is_(None))
                    | (NotificationDelivery.next_retry_at <= now_iso),
                )
                .order_by(NotificationDelivery.id)
            )
            return result.all()

    async def record_scheduler_alert_failure(
        self,
        *,
        alert_key: AlertKey,
        error_summary: str,
        now: datetime,
        threshold: int = 3,
        suppress_for: timedelta = timedelta(hours=1),
    ) -> bool:
        """Record a scheduler failure and return whether an alert should be sent."""

        now_iso = to_utc_iso(now)
        async with self._session_factory() as session, session.begin():
            state = await _get_or_create_alert_state(session, alert_key)
            state.consecutive_failures += 1
            state.last_failure_at = now_iso
            state.last_error_summary = error_summary
            state.updated_at = utc_now_iso()
            if state.consecutive_failures < threshold:
                state.alert_status = AlertStatus.FAILING.value
                return False

            suppressed = (
                state.alert_suppressed_until is not None
                and state.alert_suppressed_until > now_iso
            )
            state.alert_status = AlertStatus.ALERTED.value
            if suppressed:
                return False
            state.last_alert_sent_at = now_iso
            state.alert_suppressed_until = to_utc_iso(now + suppress_for)
            return True

    async def record_scheduler_alert_success(
        self,
        *,
        alert_key: AlertKey,
        now: datetime,
    ) -> bool:
        """Record scheduler success and return whether recovery should be announced."""

        now_iso = to_utc_iso(now)
        async with self._session_factory() as session, session.begin():
            state = await _get_or_create_alert_state(session, alert_key)
            was_failing = state.alert_status in {
                AlertStatus.FAILING.value,
                AlertStatus.ALERTED.value,
            }
            state.consecutive_failures = 0
            state.last_success_at = now_iso
            state.alert_status = (
                AlertStatus.RECOVERED.value if was_failing else AlertStatus.OK.value
            )
            state.recovered_at = now_iso if was_failing else state.recovered_at
            state.alert_suppressed_until = None
            state.updated_at = utc_now_iso()
            return was_failing


async def _get_or_create_alert_state(
    session: AsyncSession,
    alert_key: AlertKey,
) -> SchedulerAlertState:
    state = await session.scalar(
        select(SchedulerAlertState).where(SchedulerAlertState.alert_key == alert_key.value)
    )
    if state is not None:
        return state
    state = SchedulerAlertState(
        alert_key=alert_key.value,
        alert_status=AlertStatus.OK.value,
    )
    session.add(state)
    await session.flush()
    return state
