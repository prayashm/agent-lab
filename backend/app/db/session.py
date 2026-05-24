from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.config import get_settings

settings = get_settings()


def _normalize_database_url(url: str) -> str:
    """Allow Railway-style `postgres://` URLs (without `+asyncpg`).

    Railway's PG add-on injects DATABASE_URL as `postgres://user:pw@host/db`.
    SQLAlchemy async needs `postgresql+asyncpg://`. Normalize transparently.
    """
    if url.startswith("postgres://"):
        return "postgresql+asyncpg://" + url[len("postgres://"):]
    if url.startswith("postgresql://") and "+asyncpg" not in url:
        return url.replace("postgresql://", "postgresql+asyncpg://", 1)
    return url


_engine_kwargs: dict = {"echo": False, "future": True}
if settings.database_url.startswith(("postgres://", "postgresql://")):
    # Keep connections fresh across Railway's idle drops.
    _engine_kwargs["pool_pre_ping"] = True

engine = create_async_engine(_normalize_database_url(settings.database_url), **_engine_kwargs)

SessionLocal = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


@asynccontextmanager
async def session_scope() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def get_session() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        yield session
