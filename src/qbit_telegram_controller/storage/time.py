"""UTC time helpers for persisted SQLite text fields."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta


def utc_now() -> datetime:
    """Return the current timezone-aware UTC datetime."""

    return datetime.now(UTC)


def to_utc_iso(value: datetime) -> str:
    """Serialize a datetime as an ISO-8601 UTC string with a stable suffix."""

    if value.tzinfo is None:
        raise ValueError("datetime must be timezone-aware")
    utc_value = value.astimezone(UTC)
    return utc_value.isoformat(timespec="microseconds").replace("+00:00", "Z")


def utc_now_iso() -> str:
    """Return the current UTC timestamp for SQLite text storage."""

    return to_utc_iso(utc_now())


def parse_utc_iso(value: str) -> datetime:
    """Parse timestamps emitted by :func:`to_utc_iso`."""

    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC)


def calculate_scheduled_delete_at(completed_at: datetime, retention_days: int) -> str:
    """Calculate the UTC auto-delete timestamp from first completion."""

    if retention_days != 14:
        raise ValueError("retention_days must be exactly 14 for this baseline")
    return to_utc_iso(completed_at + timedelta(days=retention_days))
