"""Alembic environment for qbit-telegram-controller."""

from __future__ import annotations

import os
from logging.config import fileConfig
from pathlib import Path

from alembic import context
from sqlalchemy import engine_from_config, pool

from qbit_telegram_controller.storage.models import Base

config = context.config

if config.config_file_name is not None and config.get_section("loggers") is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata

DEFAULT_SQLITE_URLS = {"sqlite:///./bot.db", "sqlite:///bot.db"}


def _target_database_url() -> str:
    configured_url = config.get_main_option("sqlalchemy.url")
    data_dir = os.environ.get("DATA_DIR")
    if data_dir and configured_url in DEFAULT_SQLITE_URLS:
        db_path = Path(data_dir) / "bot.db"
        db_path.parent.mkdir(parents=True, exist_ok=True)
        return f"sqlite:///{db_path.as_posix()}"
    return configured_url


def run_migrations_offline() -> None:
    url = _target_database_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    section = config.get_section(config.config_ini_section, {})
    section["sqlalchemy.url"] = _target_database_url()
    connectable = engine_from_config(
        section,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
