"""initial schema"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "202606210001"
down_revision = None
branch_labels = None
depends_on = None

UTC_NOW_SQL = sa.text("(strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))")


def upgrade() -> None:
    op.create_table(
        "managed_torrent_instances",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("torrent_hash", sa.String(length=40), nullable=False),
        sa.Column("display_name", sa.Text(), nullable=True),
        sa.Column("added_by_user_id", sa.Integer(), nullable=False),
        sa.Column("input_source_type", sa.String(length=32), nullable=False),
        sa.Column("input_fingerprint", sa.String(length=64), nullable=False),
        sa.Column("retention_policy", sa.String(length=64), nullable=False),
        sa.Column("lifecycle_status", sa.String(length=32), nullable=False),
        sa.Column("added_at", sa.String(length=32), nullable=False, server_default=UTC_NOW_SQL),
        sa.Column("completed_at", sa.String(length=32), nullable=True),
        sa.Column("scheduled_delete_at", sa.String(length=32), nullable=True),
        sa.Column("deleted_at", sa.String(length=32), nullable=True),
        sa.Column("delete_reason", sa.String(length=64), nullable=True),
        sa.Column("completion_notified", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("auto_delete_failure_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_error_summary", sa.Text(), nullable=True),
        sa.Column("created_at", sa.String(length=32), nullable=False, server_default=UTC_NOW_SQL),
        sa.Column("updated_at", sa.String(length=32), nullable=False, server_default=UTC_NOW_SQL),
        sa.CheckConstraint(
            "input_source_type IN ('MAGNET', 'TORRENT_FILE', 'TORRENT_URL', "
            "'BTIH_HEX', 'BTIH_BASE32')",
            name="ck_mti_input_source_type",
        ),
        sa.CheckConstraint(
            "retention_policy IN ('KEEP_FOREVER', 'DELETE_14_DAYS_AFTER_COMPLETION')",
            name="ck_mti_retention_policy",
        ),
        sa.CheckConstraint(
            "lifecycle_status IN ('ADD_PENDING', 'ACTIVE', 'COMPLETED', 'DELETE_PENDING', "
            "'DELETED', 'MISSING_IN_QBITTORRENT', 'ADD_FAILED')",
            name="ck_mti_lifecycle_status",
        ),
        sa.CheckConstraint(
            "delete_reason IS NULL OR delete_reason IN ('USER_REQUESTED', "
            "'RETENTION_EXPIRED', 'QBITTORRENT_MISSING_RECONCILED')",
            name="ck_mti_delete_reason",
        ),
        sa.CheckConstraint("completion_notified IN (0, 1)", name="ck_mti_completion_notified"),
        sa.CheckConstraint("auto_delete_failure_count >= 0", name="ck_mti_auto_delete_failures"),
        sa.CheckConstraint("length(torrent_hash) IN (32, 40)", name="ck_mti_torrent_hash_length"),
    )
    op.create_index("idx_mti_torrent_hash", "managed_torrent_instances", ["torrent_hash"])
    op.create_index(
        "idx_mti_added_by_user_id",
        "managed_torrent_instances",
        ["added_by_user_id"],
    )
    op.create_index(
        "idx_mti_scheduled_delete_at",
        "managed_torrent_instances",
        ["scheduled_delete_at"],
    )
    op.create_index(
        "idx_mti_lifecycle_status",
        "managed_torrent_instances",
        ["lifecycle_status"],
    )
    op.create_index(
        "uq_mti_active_hash",
        "managed_torrent_instances",
        ["torrent_hash"],
        unique=True,
        sqlite_where=sa.text(
            "lifecycle_status IN ('ADD_PENDING','ACTIVE','COMPLETED','DELETE_PENDING')"
        ),
    )

    op.create_table(
        "operation_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("torrent_instance_id", sa.Integer(), nullable=True),
        sa.Column("torrent_hash", sa.String(length=40), nullable=True),
        sa.Column("actor_user_id", sa.Integer(), nullable=True),
        sa.Column("operation_type", sa.String(length=32), nullable=False),
        sa.Column("operation_result", sa.String(length=32), nullable=False),
        sa.Column("error_code", sa.String(length=128), nullable=True),
        sa.Column("error_summary", sa.Text(), nullable=True),
        sa.Column("occurred_at", sa.String(length=32), nullable=False, server_default=UTC_NOW_SQL),
        sa.Column("metadata_json", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["torrent_instance_id"], ["managed_torrent_instances.id"]),
        sa.CheckConstraint(
            "operation_type IN ('ADD', 'PAUSE', 'RESUME', 'DELETE_WITH_FILES', "
            "'CHANGE_RETENTION', 'AUTO_DELETE', 'STATUS_VIEW', 'LIST_VIEW', 'DETAIL_VIEW')",
            name="ck_events_operation_type",
        ),
        sa.CheckConstraint(
            "operation_result IN ('SUCCESS', 'FAILED', 'IDEMPOTENT_NOOP')",
            name="ck_events_operation_result",
        ),
    )
    op.create_index(
        "idx_events_instance_time",
        "operation_events",
        ["torrent_instance_id", "occurred_at"],
    )
    op.create_index("idx_events_hash_time", "operation_events", ["torrent_hash", "occurred_at"])
    op.create_index("idx_events_actor_time", "operation_events", ["actor_user_id", "occurred_at"])
    op.create_index("idx_events_type_time", "operation_events", ["operation_type", "occurred_at"])

    op.create_table(
        "notification_deliveries",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("torrent_instance_id", sa.Integer(), nullable=True),
        sa.Column("alert_key", sa.String(length=64), nullable=True),
        sa.Column("recipient_user_id", sa.Integer(), nullable=False),
        sa.Column("notification_type", sa.String(length=64), nullable=False),
        sa.Column(
            "delivery_status",
            sa.String(length=32),
            nullable=False,
            server_default="PENDING",
        ),
        sa.Column("dedupe_key", sa.String(length=128), nullable=False),
        sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("next_retry_at", sa.String(length=32), nullable=True),
        sa.Column("last_error_summary", sa.Text(), nullable=True),
        sa.Column("created_at", sa.String(length=32), nullable=False, server_default=UTC_NOW_SQL),
        sa.Column("sent_at", sa.String(length=32), nullable=True),
        sa.Column("updated_at", sa.String(length=32), nullable=False, server_default=UTC_NOW_SQL),
        sa.ForeignKeyConstraint(["torrent_instance_id"], ["managed_torrent_instances.id"]),
        sa.CheckConstraint(
            "notification_type IN ('COMPLETION', 'AUTO_DELETE_SUCCESS', "
            "'AUTO_DELETE_FAILURE_ALERT', 'QBITTORRENT_UNAVAILABLE_ALERT', "
            "'QBITTORRENT_RECOVERED')",
            name="ck_notifications_type",
        ),
        sa.CheckConstraint(
            "delivery_status IN ('PENDING', 'SENT', 'FAILED', 'SUPPRESSED')",
            name="ck_notifications_delivery_status",
        ),
        sa.CheckConstraint("attempt_count >= 0", name="ck_notifications_attempt_count"),
    )
    op.create_index(
        "uq_notification_dedupe_key",
        "notification_deliveries",
        ["dedupe_key"],
        unique=True,
    )
    op.create_index(
        "idx_notifications_pending",
        "notification_deliveries",
        ["delivery_status", "next_retry_at"],
    )
    op.create_index(
        "idx_notifications_recipient",
        "notification_deliveries",
        ["recipient_user_id", "created_at"],
    )

    op.create_table(
        "scheduler_alert_states",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("alert_key", sa.String(length=64), nullable=False),
        sa.Column("alert_status", sa.String(length=32), nullable=False, server_default="OK"),
        sa.Column("consecutive_failures", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_failure_at", sa.String(length=32), nullable=True),
        sa.Column("last_success_at", sa.String(length=32), nullable=True),
        sa.Column("last_alert_sent_at", sa.String(length=32), nullable=True),
        sa.Column("alert_suppressed_until", sa.String(length=32), nullable=True),
        sa.Column("recovered_at", sa.String(length=32), nullable=True),
        sa.Column("last_error_summary", sa.Text(), nullable=True),
        sa.Column("updated_at", sa.String(length=32), nullable=False, server_default=UTC_NOW_SQL),
        sa.CheckConstraint(
            "alert_key IN ('AUTO_DELETE_FAILURES', 'QBITTORRENT_CONNECTION_FAILURES')",
            name="ck_alerts_key",
        ),
        sa.CheckConstraint(
            "alert_status IN ('OK', 'FAILING', 'ALERTED', 'RECOVERED')",
            name="ck_alerts_status",
        ),
        sa.CheckConstraint("consecutive_failures >= 0", name="ck_alerts_failures"),
    )
    op.create_index("uq_scheduler_alert_key", "scheduler_alert_states", ["alert_key"], unique=True)

    op.create_table(
        "interaction_tokens",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("token", sa.String(length=128), nullable=False),
        sa.Column("callback_type", sa.String(length=32), nullable=False),
        sa.Column("created_by_user_id", sa.Integer(), nullable=False),
        sa.Column("torrent_instance_id", sa.Integer(), nullable=True),
        sa.Column("torrent_hash", sa.String(length=40), nullable=True),
        sa.Column("context_json", sa.Text(), nullable=False),
        sa.Column("expires_at", sa.String(length=32), nullable=False),
        sa.Column("consumed_at", sa.String(length=32), nullable=True),
        sa.Column("created_at", sa.String(length=32), nullable=False, server_default=UTC_NOW_SQL),
        sa.ForeignKeyConstraint(["torrent_instance_id"], ["managed_torrent_instances.id"]),
        sa.CheckConstraint(
            "callback_type IN ('PAGE', 'DETAIL', 'REFRESH', 'AUTO_REFRESH_START', "
            "'AUTO_REFRESH_STOP', 'PAUSE', 'RESUME', 'DELETE_REQUEST', 'DELETE_CONFIRM', "
            "'RETENTION_SELECT', 'RETENTION_UPDATE', 'BACK', 'CANCEL')",
            name="ck_interactions_callback_type",
        ),
    )
    op.create_index("idx_interaction_token", "interaction_tokens", ["token"])
    op.create_index("idx_interaction_expires_at", "interaction_tokens", ["expires_at"])
    op.create_index(
        "idx_interaction_user_type",
        "interaction_tokens",
        ["created_by_user_id", "callback_type"],
    )
    op.create_index("uq_interaction_token", "interaction_tokens", ["token"], unique=True)

    op.create_table(
        "schema_metadata",
        sa.Column("key", sa.String(length=64), primary_key=True),
        sa.Column("value", sa.Text(), nullable=False),
        sa.Column("updated_at", sa.String(length=32), nullable=False, server_default=UTC_NOW_SQL),
    )
    op.bulk_insert(
        sa.table(
            "schema_metadata",
            sa.column("key", sa.String()),
            sa.column("value", sa.String()),
        ),
        [
            {"key": "schema_version", "value": revision},
            {"key": "created_by", "value": "qbit-telegram-controller"},
        ],
    )


def downgrade() -> None:
    op.drop_table("schema_metadata")
    op.drop_index("uq_interaction_token", table_name="interaction_tokens")
    op.drop_index("idx_interaction_user_type", table_name="interaction_tokens")
    op.drop_index("idx_interaction_expires_at", table_name="interaction_tokens")
    op.drop_index("idx_interaction_token", table_name="interaction_tokens")
    op.drop_table("interaction_tokens")
    op.drop_index("uq_scheduler_alert_key", table_name="scheduler_alert_states")
    op.drop_table("scheduler_alert_states")
    op.drop_index("idx_notifications_recipient", table_name="notification_deliveries")
    op.drop_index("idx_notifications_pending", table_name="notification_deliveries")
    op.drop_index("uq_notification_dedupe_key", table_name="notification_deliveries")
    op.drop_table("notification_deliveries")
    op.drop_index("idx_events_type_time", table_name="operation_events")
    op.drop_index("idx_events_actor_time", table_name="operation_events")
    op.drop_index("idx_events_hash_time", table_name="operation_events")
    op.drop_index("idx_events_instance_time", table_name="operation_events")
    op.drop_table("operation_events")
    op.drop_index("uq_mti_active_hash", table_name="managed_torrent_instances")
    op.drop_index("idx_mti_lifecycle_status", table_name="managed_torrent_instances")
    op.drop_index("idx_mti_scheduled_delete_at", table_name="managed_torrent_instances")
    op.drop_index("idx_mti_added_by_user_id", table_name="managed_torrent_instances")
    op.drop_index("idx_mti_torrent_hash", table_name="managed_torrent_instances")
    op.drop_table("managed_torrent_instances")
