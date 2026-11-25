"""Contract generation, adapters and dependency conflict detection (docs 12)."""

from reforge_api.compatibility.contracts import (
    canonical_models_ts,
    contract_ts,
    write_contracts,
)
from reforge_api.compatibility.dependencies import (
    DependencyConflict,
    DependencyEdge,
    detect_conflicts,
    edges_from_analyses,
    merged_dependencies,
)
from reforge_api.compatibility.integration import (
    generate_adapters,
    integration_order,
    write_adapters,
    write_app_scaffold,
)

__all__ = [
    "DependencyConflict",
    "DependencyEdge",
    "canonical_models_ts",
    "contract_ts",
    "detect_conflicts",
    "edges_from_analyses",
    "generate_adapters",
    "integration_order",
    "merged_dependencies",
    "write_adapters",
    "write_app_scaffold",
    "write_contracts",
]
