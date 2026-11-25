"""Timezone-aware timestamps."""

from __future__ import annotations

from datetime import UTC, datetime


def utcnow() -> datetime:
    return datetime.now(UTC)


def ensure_aware(value: datetime) -> datetime:
    """SQLite returns naive datetimes even for timezone columns."""
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value
