"""Server-sent events with Last-Event-ID resume (docs 17.1, 18).

The outbox id is monotonic, so a reconnecting client passes the last id it saw
and receives exactly the events it missed.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Awaitable, Callable

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from reforge_api.domain.models import Event

HEARTBEAT_SECONDS = 15.0
POLL_SECONDS = 1.0
MAX_STREAM_SECONDS = 55.0

_shutting_down = False


def mark_sse_shutdown() -> None:
    global _shutting_down
    _shutting_down = True


def reset_sse_shutdown() -> None:
    global _shutting_down
    _shutting_down = False


def format_sse(event: Event) -> str:
    data = {
        "id": event.id,
        "project_id": event.project_id,
        "workflow_id": event.workflow_id,
        "build_id": event.build_id,
        "type": event.event_type,
        "schema_version": event.schema_version,
        "payload": event.payload,
        "correlation_id": event.correlation_id,
        "created_at": event.created_at.isoformat() if event.created_at else None,
    }
    return (
        f"id: {event.id}\n"
        f"event: {event.event_type}\n"
        f"data: {json.dumps(data, default=str)}\n\n"
    )


def parse_cursor(last_event_id: str | None) -> int | None:
    if not last_event_id:
        return None
    try:
        return int(last_event_id)
    except ValueError:
        return None


async def event_stream(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    project_id: str,
    last_event_id: str | None = None,
    is_disconnected: Callable[[], Awaitable[bool]] | None = None,
) -> AsyncIterator[str]:
    """Poll the outbox and yield SSE frames until the client disconnects."""
    cursor = parse_cursor(last_event_id)
    idle = 0.0
    elapsed = 0.0
    while not _shutting_down and elapsed < MAX_STREAM_SECONDS:
        async with session_factory() as session:
            statement = select(Event).where(Event.project_id == project_id)
            if cursor is not None:
                statement = statement.where(Event.id > cursor)
            rows = (
                (await session.execute(statement.order_by(Event.id).limit(200))).scalars().all()
            )

        if rows:
            for row in rows:
                cursor = row.id
                yield format_sse(row)
            idle = 0.0
        else:
            idle += POLL_SECONDS

        if _shutting_down or (is_disconnected is not None and await is_disconnected()):
            return
        if idle >= HEARTBEAT_SECONDS:
            idle = 0.0
            yield ": heartbeat\n\n"
        await asyncio.sleep(POLL_SECONDS)
        elapsed += POLL_SECONDS
