"""structlog configuration with correlation ids and redaction."""

from __future__ import annotations

import contextvars
import logging
import uuid
from typing import Any

import structlog

from reforge_observability.redaction import redact_mapping

_correlation_id: contextvars.ContextVar[str] = contextvars.ContextVar("reforge_correlation_id", default="")
_context: contextvars.ContextVar[dict[str, Any] | None] = contextvars.ContextVar(
    "reforge_log_context", default=None
)


def new_correlation_id() -> str:
    correlation_id = uuid.uuid4().hex
    _correlation_id.set(correlation_id)
    return correlation_id


def current_correlation_id() -> str:
    return _correlation_id.get() or ""


def set_correlation_id(value: str) -> str:
    _correlation_id.set(value)
    return value


def bind_context(**values: Any) -> None:
    merged = {
        **(_context.get() or {}),
        **{key: value for key, value in values.items() if value is not None},
    }
    _context.set(merged)


def clear_context() -> None:
    _context.set({})
    _correlation_id.set("")


def _context_processor(_logger: Any, _name: str, event_dict: dict[str, Any]) -> dict[str, Any]:
    correlation_id = _correlation_id.get()
    if correlation_id:
        event_dict.setdefault("correlation_id", correlation_id)
    for key, value in (_context.get() or {}).items():
        event_dict.setdefault(key, value)
    return event_dict


def _redaction_processor(_logger: Any, _name: str, event_dict: dict[str, Any]) -> dict[str, Any]:
    return redact_mapping(event_dict)


_configured = False


def configure_logging(*, json_output: bool = True, level: str = "INFO") -> None:
    """Configure structlog once per process."""
    global _configured
    logging.basicConfig(format="%(message)s", level=getattr(logging, level.upper(), logging.INFO))
    renderer: Any = (
        structlog.processors.JSONRenderer() if json_output else structlog.dev.ConsoleRenderer()
    )
    processors: list[Any] = [
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        _context_processor,
        _redaction_processor,
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
        renderer,
    ]
    structlog.configure(
        processors=processors,
        wrapper_class=structlog.make_filtering_bound_logger(
            getattr(logging, level.upper(), logging.INFO)
        ),
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )
    _configured = True


def get_logger(name: str = "reforge") -> Any:
    if not _configured:
        configure_logging()
    return structlog.get_logger(name)
