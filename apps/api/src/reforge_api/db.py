"""Async database engine, session factory and health probes."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import JSON, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from reforge_api.settings import get_settings

JsonType = JSON().with_variant(JSONB(), "postgresql")


def create_engine(url: str | None = None) -> AsyncEngine:
    settings = get_settings()
    target = url or settings.database_url
    kwargs: dict[str, object] = {"pool_pre_ping": True}
    if target.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    else:
        kwargs["pool_size"] = 10
        kwargs["max_overflow"] = 20
    return create_async_engine(target, **kwargs)


settings = get_settings()
engine: AsyncEngine = create_engine()
SessionFactory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


async def get_session() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency; overridden in tests with a scoped session."""
    async with SessionFactory() as session:
        yield session


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    """Dependency for long-lived streams (SSE) that need their own sessions."""
    return SessionFactory


@asynccontextmanager
async def session_scope() -> AsyncIterator[AsyncSession]:
    """Session for background work outside the request lifecycle."""
    async with SessionFactory() as session:
        yield session
        await session.commit()


async def check_database(target: AsyncEngine | None = None) -> bool:
    selected = target or engine
    try:
        async with selected.connect() as connection:
            await connection.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


async def check_redis() -> bool:
    url = settings.redis_url
    if not url:
        return False
    try:
        from redis.asyncio import Redis

        client = Redis.from_url(url, socket_connect_timeout=1.5, socket_timeout=1.5)
        try:
            await client.ping()
            return True
        finally:
            await client.aclose()
    except Exception:
        return False


async def dispose_engine() -> None:
    await engine.dispose()
