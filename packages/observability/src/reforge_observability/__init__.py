"""Structured logging, correlation context and secret redaction (docs 21.1, 16.3)."""

from reforge_observability.logging import (
    bind_context,
    clear_context,
    configure_logging,
    current_correlation_id,
    get_logger,
    new_correlation_id,
    set_correlation_id,
)
from reforge_observability.metrics import Metrics, metrics
from reforge_observability.redaction import redact_mapping, redact_text

__all__ = [
    "Metrics",
    "metrics",
    "bind_context",
    "clear_context",
    "configure_logging",
    "current_correlation_id",
    "get_logger",
    "new_correlation_id",
    "redact_mapping",
    "redact_text",
    "set_correlation_id",
]
