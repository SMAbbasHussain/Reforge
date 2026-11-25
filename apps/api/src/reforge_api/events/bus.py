"""Event publication through the transactional outbox (docs 18).

Events are appended inside the caller's transaction. Consumers poll by
monotonic id, so a database commit and event publication can never diverge.
"""

from __future__ import annotations

from typing import Any

from reforge_observability import current_correlation_id, metrics
from sqlalchemy.ext.asyncio import AsyncSession

from reforge_api.domain.models import Event
from reforge_api.events.types import EVENT_SCHEMA_VERSION, EventType


async def publish(
    db: AsyncSession,
    *,
    project_id: str,
    event_type: EventType | str,
    payload: dict[str, Any] | None = None,
    workflow_id: str | None = None,
    build_id: str | None = None,
    correlation_id: str | None = None,
) -> Event:
    resolved_type = EventType(event_type).value
    event = Event(
        project_id=project_id,
        workflow_id=workflow_id,
        build_id=build_id,
        event_type=resolved_type,
        schema_version=EVENT_SCHEMA_VERSION,
        payload=payload or {},
        correlation_id=correlation_id or current_correlation_id() or None,
        published=True,
    )
    db.add(event)
    await db.flush()
    metrics.increment("events.published", event_type=resolved_type)
    return event
