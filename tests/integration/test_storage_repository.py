from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from qbit_telegram_controller.storage import (
    Base,
    CallbackType,
    DeleteReason,
    DeliveryStatus,
    InputSourceType,
    LifecycleStatus,
    ManagedTorrentInstance,
    NotificationDelivery,
    NotificationType,
    OperationEvent,
    RetentionPolicy,
    StorageRepository,
)
from qbit_telegram_controller.storage.time import calculate_scheduled_delete_at, parse_utc_iso

HASH = "0123456789abcdef0123456789abcdef01234567"
FINGERPRINT = "f" * 64


@pytest.fixture()
async def session_factory() -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    try:
        yield async_sessionmaker(engine, expire_on_commit=False)
    finally:
        await engine.dispose()


async def create_instance(
    repository: StorageRepository,
    *,
    torrent_hash: str = HASH,
    retention_policy: RetentionPolicy = RetentionPolicy.KEEP_FOREVER,
) -> ManagedTorrentInstance:
    return await repository.record_add_intent(
        torrent_hash=torrent_hash,
        added_by_user_id=1001,
        input_source_type=InputSourceType.MAGNET,
        input_fingerprint=FINGERPRINT,
        retention_policy=retention_policy,
        display_name="Example",
    )


async def test_record_add_intent_writes_instance_and_event_atomically(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    repository = StorageRepository(session_factory)

    instance = await create_instance(repository)

    async with session_factory() as session:
        instance_count = len(
            (await session.execute(select(ManagedTorrentInstance))).scalars().all()
        )
        events = (await session.execute(select(OperationEvent))).scalars().all()
        notifications = (await session.execute(select(NotificationDelivery))).scalars().all()

    assert instance.id == 1
    assert instance.lifecycle_status == LifecycleStatus.ADD_PENDING.value
    assert instance_count == 1
    assert len(events) == 1
    assert events[0].torrent_instance_id == instance.id
    assert notifications == []


async def test_active_hash_unique_until_deleted(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    repository = StorageRepository(session_factory)
    first = await create_instance(repository)

    with pytest.raises(IntegrityError):
        await create_instance(repository)

    await repository.mark_instance_deleted(first.id, delete_reason=DeleteReason.USER_REQUESTED)
    second = await create_instance(repository)

    assert second.id != first.id


async def test_completion_time_is_utc_and_scheduled_delete_uses_first_completion(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    repository = StorageRepository(session_factory)
    instance = await create_instance(
        repository,
        retention_policy=RetentionPolicy.DELETE_14_DAYS_AFTER_COMPLETION,
    )
    completed_at = datetime(2026, 6, 1, tzinfo=UTC)

    completed = await repository.mark_instance_completed(
        instance.id,
        completed_at=completed_at,
        retention_days=14,
    )
    second = await repository.mark_instance_completed(
        instance.id,
        completed_at=completed_at + timedelta(days=1),
        retention_days=14,
    )

    assert completed.completed_at == "2026-06-01T00:00:00.000000Z"
    assert completed.scheduled_delete_at == "2026-06-15T00:00:00.000000Z"
    assert second.completed_at == completed.completed_at
    assert parse_utc_iso(second.scheduled_delete_at or "") == datetime(2026, 6, 15, tzinfo=UTC)
    assert calculate_scheduled_delete_at(completed_at, 14) == completed.scheduled_delete_at


async def test_notification_dedupe_and_token_consumption(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    repository = StorageRepository(session_factory)
    instance = await create_instance(repository)

    first = await repository.create_notification_delivery(
        recipient_user_id=1001,
        notification_type=NotificationType.COMPLETION,
        dedupe_key=f"completion:{instance.id}",
        torrent_instance_id=instance.id,
    )
    duplicate = await repository.create_notification_delivery(
        recipient_user_id=1001,
        notification_type=NotificationType.COMPLETION,
        dedupe_key=f"completion:{instance.id}",
        torrent_instance_id=instance.id,
    )
    token = await repository.create_interaction_token(
        token="delete-token",
        callback_type=CallbackType.DELETE_CONFIRM,
        created_by_user_id=1001,
        context_json="{}",
        expires_at=datetime.now(UTC) + timedelta(minutes=5),
        torrent_instance_id=instance.id,
        torrent_hash=HASH,
    )

    consumed = await repository.consume_interaction_token(token.token, now=datetime.now(UTC))
    consumed_again = await repository.consume_interaction_token(token.token, now=datetime.now(UTC))

    assert duplicate.id == first.id
    assert consumed is not None
    assert consumed.consumed_at is not None
    assert consumed_again is None


async def test_non_consuming_interaction_token_validation(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    repository = StorageRepository(session_factory)
    expires_at = datetime(2026, 6, 1, tzinfo=UTC) + timedelta(minutes=30)
    await repository.create_interaction_token(
        token="page-token",
        callback_type=CallbackType.PAGE,
        created_by_user_id=1001,
        context_json='{"page":2}',
        expires_at=expires_at,
    )

    first = await repository.get_valid_interaction_token(
        "page-token",
        callback_type=CallbackType.PAGE,
        created_by_user_id=1001,
        now=datetime(2026, 6, 1, tzinfo=UTC),
    )
    second = await repository.get_valid_interaction_token(
        "page-token",
        callback_type=CallbackType.PAGE,
        created_by_user_id=1001,
        now=datetime(2026, 6, 1, tzinfo=UTC),
    )
    wrong_user = await repository.get_valid_interaction_token(
        "page-token",
        callback_type=CallbackType.PAGE,
        created_by_user_id=1002,
        now=datetime(2026, 6, 1, tzinfo=UTC),
    )
    expired = await repository.get_valid_interaction_token(
        "page-token",
        callback_type=CallbackType.PAGE,
        created_by_user_id=1001,
        now=expires_at,
    )

    assert first is not None
    assert second is not None
    assert first.consumed_at is None
    assert wrong_user is None
    assert expired is None


async def test_recovery_queries_find_pending_states(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    repository = StorageRepository(session_factory)
    add_pending = await create_instance(repository)
    delete_pending = await create_instance(repository, torrent_hash="a" * 40)
    await repository.mark_instance_active(delete_pending.id)

    async with session_factory() as session, session.begin():
        stored = await session.get_one(ManagedTorrentInstance, delete_pending.id)
        stored.lifecycle_status = LifecycleStatus.DELETE_PENDING.value

    await repository.create_notification_delivery(
        recipient_user_id=1001,
        notification_type=NotificationType.COMPLETION,
        dedupe_key=f"completion:{add_pending.id}",
        torrent_instance_id=add_pending.id,
    )

    add_pending_instances = await repository.list_add_pending_instances()
    delete_pending_instances = await repository.list_delete_pending_instances()
    due_notifications = await repository.list_due_notifications(now=datetime.now(UTC))

    assert [instance.id for instance in add_pending_instances] == [add_pending.id]
    assert [instance.id for instance in delete_pending_instances] == [delete_pending.id]
    assert [delivery.delivery_status for delivery in due_notifications] == [
        DeliveryStatus.PENDING.value
    ]
