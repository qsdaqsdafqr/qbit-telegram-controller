"""Database engine and session helpers."""

from __future__ import annotations

from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine


def sqlite_url_from_data_dir(data_dir: Path | str) -> str:
    """Return the default async SQLite URL for the configured data directory."""

    path = Path(data_dir) / "bot.db"
    return f"sqlite+aiosqlite:///{path.as_posix()}"


def create_session_factory(database_url: str) -> async_sessionmaker[AsyncSession]:
    """Create an async session factory with commit-stable model attributes."""

    engine = create_async_engine(database_url)
    return async_sessionmaker(engine, expire_on_commit=False)
