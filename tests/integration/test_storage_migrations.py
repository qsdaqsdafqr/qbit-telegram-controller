from __future__ import annotations

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text


def test_alembic_upgrade_creates_expected_schema(tmp_path: Path) -> None:
    db_path = tmp_path / "bot.db"
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path.as_posix()}")

    command.upgrade(cfg, "head")

    engine = create_engine(f"sqlite:///{db_path.as_posix()}")
    try:
        inspector = inspect(engine)
        table_names = set(inspector.get_table_names())
        assert {
            "managed_torrent_instances",
            "operation_events",
            "notification_deliveries",
            "scheduler_alert_states",
            "interaction_tokens",
            "schema_metadata",
            "alembic_version",
        } <= table_names

        mti_indexes = {
            index["name"] for index in inspector.get_indexes("managed_torrent_instances")
        }
        assert "uq_mti_active_hash" in mti_indexes
        assert "idx_mti_scheduled_delete_at" in mti_indexes

        mti_checks = {
            constraint["name"]
            for constraint in inspector.get_check_constraints("managed_torrent_instances")
        }
        assert "ck_mti_lifecycle_status" in mti_checks
        assert "ck_mti_retention_policy" in mti_checks
        assert "ck_mti_torrent_hash_length" in mti_checks

        with engine.connect() as connection:
            rows = {
                row["key"]: row["value"]
                for row in connection.execute(
                    text("SELECT key, value FROM schema_metadata")
                ).mappings()
            }
        assert rows["schema_version"] == "202606210001"
        assert rows["created_by"] == "qbit-telegram-controller"
    finally:
        engine.dispose()


def test_alembic_upgrade_uses_data_dir_for_default_sqlite_url(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data_dir = tmp_path / "data"
    db_path = data_dir / "bot.db"
    monkeypatch.setenv("DATA_DIR", str(data_dir))
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", "sqlite:///./bot.db")

    command.upgrade(cfg, "head")

    engine = create_engine(f"sqlite:///{db_path.as_posix()}")
    try:
        inspector = inspect(engine)
        table_names = set(inspector.get_table_names())
        assert "managed_torrent_instances" in table_names
        assert "operation_events" in table_names
    finally:
        engine.dispose()
