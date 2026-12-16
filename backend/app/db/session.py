"""Async SQLAlchemy engine and session management."""

from __future__ import annotations

from collections.abc import AsyncIterator
from functools import lru_cache
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.config import get_settings


def prepare_async_engine_args(database_url: str) -> tuple[str, dict[str, Any]]:
    """Normalize Postgres URLs for asyncpg and convert sslmode query params to connect_args."""
    url = database_url.strip()
    if url.startswith("postgres://"):
        url = "postgresql+asyncpg://" + url[len("postgres://") :]
    elif url.startswith("postgresql://") and "+asyncpg" not in url:
        url = "postgresql+asyncpg://" + url[len("postgresql://") :]

    parts = urlsplit(url)
    query_items = parse_qsl(parts.query, keep_blank_values=True)
    connect_args: dict[str, Any] = {}
    filtered_query: list[tuple[str, str]] = []

    for key, val in query_items:
        lower = key.lower()
        if lower == "sslmode":
            if val.lower() in {"require", "verify-ca", "verify-full"}:
                connect_args["ssl"] = "require"
        elif lower == "channel_binding":
            # asyncpg does not accept libpq's channel_binding keyword parameter.
            continue
        else:
            filtered_query.append((key, val))

    clean_url = urlunsplit(
        (parts.scheme, parts.netloc, parts.path, urlencode(filtered_query), parts.fragment)
    )
    return clean_url, connect_args


def normalize_async_database_url(database_url: str) -> str:
    """Return normalized postgresql+asyncpg:// URL without incompatible libpq query args."""
    clean_url, _ = prepare_async_engine_args(database_url)
    return clean_url


@lru_cache
def get_engine() -> AsyncEngine:
    """Return cached async SQLAlchemy engine."""
    settings = get_settings()
    url, connect_args = prepare_async_engine_args(settings.database_url)
    return create_async_engine(url, pool_pre_ping=True, connect_args=connect_args)


@lru_cache
def get_session_factory() -> async_sessionmaker[AsyncSession]:
    """Return cached async session factory."""
    return async_sessionmaker(get_engine(), expire_on_commit=False)


async def get_db_session() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency yielding a scoped async DB session."""
    factory = get_session_factory()
    async with factory() as session:
        yield session
