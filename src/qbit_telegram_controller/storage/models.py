"""SQLAlchemy models for the SQLite persistence layer."""

from __future__ import annotations

from enum import StrEnum

from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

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
from .time import utc_now_iso


def _enum_values(enum_type: type[StrEnum]) -> str:
    return ", ".join(f"'{item.value}'" for item in enum_type)


class Base(DeclarativeBase):
    """Base class for storage models."""


class ManagedTorrentInstance(Base):
    """A single Bot-managed torrent lifecycle instance."""

    __tablename__ = "managed_torrent_instances"
    __table_args__ = (
        CheckConstraint(
            f"input_source_type IN ({_enum_values(InputSourceType)})",
            name="ck_mti_input_source_type",
        ),
        CheckConstraint(
            f"retention_policy IN ({_enum_values(RetentionPolicy)})",
            name="ck_mti_retention_policy",
        ),
        CheckConstraint(
            f"lifecycle_status IN ({_enum_values(LifecycleStatus)})",
            name="ck_mti_lifecycle_status",
        ),
        CheckConstraint(
            f"delete_reason IS NULL OR delete_reason IN ({_enum_values(DeleteReason)})",
            name="ck_mti_delete_reason",
        ),
        CheckConstraint("completion_notified IN (0, 1)", name="ck_mti_completion_notified"),
        CheckConstraint("auto_delete_failure_count >= 0", name="ck_mti_auto_delete_failures"),
        CheckConstraint("length(torrent_hash) IN (32, 40)", name="ck_mti_torrent_hash_length"),
        Index("idx_mti_torrent_hash", "torrent_hash"),
        Index("idx_mti_added_by_user_id", "added_by_user_id"),
        Index("idx_mti_scheduled_delete_at", "scheduled_delete_at"),
        Index("idx_mti_lifecycle_status", "lifecycle_status"),
        Index(
            "uq_mti_active_hash",
            "torrent_hash",
            unique=True,
            sqlite_where=text(
                "lifecycle_status IN ('ADD_PENDING','ACTIVE','COMPLETED','DELETE_PENDING')"
            ),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    torrent_hash: Mapped[str] = mapped_column(String(40), nullable=False)
    display_name: Mapped[str | None] = mapped_column(Text)
    added_by_user_id: Mapped[int] = mapped_column(Integer, nullable=False)
    input_source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    input_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    retention_policy: Mapped[str] = mapped_column(String(64), nullable=False)
    lifecycle_status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=LifecycleStatus.ADD_PENDING.value,
    )
    added_at: Mapped[str] = mapped_column(String(32), nullable=False, default=utc_now_iso)
    completed_at: Mapped[str | None] = mapped_column(String(32))
    scheduled_delete_at: Mapped[str | None] = mapped_column(String(32))
    deleted_at: Mapped[str | None] = mapped_column(String(32))
    delete_reason: Mapped[str | None] = mapped_column(String(64))
    completion_notified: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    auto_delete_failure_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error_summary: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(String(32), nullable=False, default=utc_now_iso)
    updated_at: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=utc_now_iso,
        onupdate=utc_now_iso,
    )


class OperationEvent(Base):
    """Auditable operation event."""

    __tablename__ = "operation_events"
    __table_args__ = (
        CheckConstraint(
            f"operation_type IN ({_enum_values(OperationType)})",
            name="ck_events_operation_type",
        ),
        CheckConstraint(
            f"operation_result IN ({_enum_values(OperationResult)})",
            name="ck_events_operation_result",
        ),
        Index("idx_events_instance_time", "torrent_instance_id", "occurred_at"),
        Index("idx_events_hash_time", "torrent_hash", "occurred_at"),
        Index("idx_events_actor_time", "actor_user_id", "occurred_at"),
        Index("idx_events_type_time", "operation_type", "occurred_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    torrent_instance_id: Mapped[int | None] = mapped_column(
        ForeignKey("managed_torrent_instances.id")
    )
    torrent_hash: Mapped[str | None] = mapped_column(String(40))
    actor_user_id: Mapped[int | None] = mapped_column(Integer)
    operation_type: Mapped[str] = mapped_column(String(32), nullable=False)
    operation_result: Mapped[str] = mapped_column(String(32), nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(128))
    error_summary: Mapped[str | None] = mapped_column(Text)
    occurred_at: Mapped[str] = mapped_column(String(32), nullable=False, default=utc_now_iso)
    metadata_json: Mapped[str | None] = mapped_column(Text)


class NotificationDelivery(Base):
    """Notification delivery and retry state."""

    __tablename__ = "notification_deliveries"
    __table_args__ = (
        CheckConstraint(
            f"notification_type IN ({_enum_values(NotificationType)})",
            name="ck_notifications_type",
        ),
        CheckConstraint(
            f"delivery_status IN ({_enum_values(DeliveryStatus)})",
            name="ck_notifications_delivery_status",
        ),
        CheckConstraint("attempt_count >= 0", name="ck_notifications_attempt_count"),
        Index("uq_notification_dedupe_key", "dedupe_key", unique=True),
        Index("idx_notifications_pending", "delivery_status", "next_retry_at"),
        Index("idx_notifications_recipient", "recipient_user_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    torrent_instance_id: Mapped[int | None] = mapped_column(
        ForeignKey("managed_torrent_instances.id")
    )
    alert_key: Mapped[str | None] = mapped_column(String(64))
    recipient_user_id: Mapped[int] = mapped_column(Integer, nullable=False)
    notification_type: Mapped[str] = mapped_column(String(64), nullable=False)
    delivery_status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=DeliveryStatus.PENDING.value,
    )
    dedupe_key: Mapped[str] = mapped_column(String(128), nullable=False)
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    next_retry_at: Mapped[str | None] = mapped_column(String(32))
    last_error_summary: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(String(32), nullable=False, default=utc_now_iso)
    sent_at: Mapped[str | None] = mapped_column(String(32))
    updated_at: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=utc_now_iso,
        onupdate=utc_now_iso,
    )


class SchedulerAlertState(Base):
    """Current scheduler alert state."""

    __tablename__ = "scheduler_alert_states"
    __table_args__ = (
        CheckConstraint(f"alert_key IN ({_enum_values(AlertKey)})", name="ck_alerts_key"),
        CheckConstraint(
            f"alert_status IN ({_enum_values(AlertStatus)})",
            name="ck_alerts_status",
        ),
        CheckConstraint("consecutive_failures >= 0", name="ck_alerts_failures"),
        Index("uq_scheduler_alert_key", "alert_key", unique=True),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    alert_key: Mapped[str] = mapped_column(String(64), nullable=False)
    alert_status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=AlertStatus.OK.value,
    )
    consecutive_failures: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_failure_at: Mapped[str | None] = mapped_column(String(32))
    last_success_at: Mapped[str | None] = mapped_column(String(32))
    last_alert_sent_at: Mapped[str | None] = mapped_column(String(32))
    alert_suppressed_until: Mapped[str | None] = mapped_column(String(32))
    recovered_at: Mapped[str | None] = mapped_column(String(32))
    last_error_summary: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=utc_now_iso,
        onupdate=utc_now_iso,
    )


class InteractionToken(Base):
    """Telegram callback context token."""

    __tablename__ = "interaction_tokens"
    __table_args__ = (
        CheckConstraint(
            f"callback_type IN ({_enum_values(CallbackType)})",
            name="ck_interactions_callback_type",
        ),
        Index("idx_interaction_token", "token"),
        Index("idx_interaction_expires_at", "expires_at"),
        Index("idx_interaction_user_type", "created_by_user_id", "callback_type"),
        Index("uq_interaction_token", "token", unique=True),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    token: Mapped[str] = mapped_column(String(128), nullable=False)
    callback_type: Mapped[str] = mapped_column(String(32), nullable=False)
    created_by_user_id: Mapped[int] = mapped_column(Integer, nullable=False)
    torrent_instance_id: Mapped[int | None] = mapped_column(
        ForeignKey("managed_torrent_instances.id")
    )
    torrent_hash: Mapped[str | None] = mapped_column(String(40))
    context_json: Mapped[str] = mapped_column(Text, nullable=False)
    expires_at: Mapped[str] = mapped_column(String(32), nullable=False)
    consumed_at: Mapped[str | None] = mapped_column(String(32))
    created_at: Mapped[str] = mapped_column(String(32), nullable=False, default=utc_now_iso)


class SchemaMetadata(Base):
    """Schema metadata key-value row."""

    __tablename__ = "schema_metadata"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[str] = mapped_column(String(32), nullable=False, default=utc_now_iso)
