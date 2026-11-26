"""Progressive repository discovery (ADR 0009)."""

from reforge_api.discovery.funnel import (
    FunnelBudget,
    FunnelCandidate,
    FunnelOutcome,
    cached_candidates,
    run_funnel,
)

__all__ = [
    "FunnelBudget",
    "FunnelCandidate",
    "FunnelOutcome",
    "cached_candidates",
    "run_funnel",
]
