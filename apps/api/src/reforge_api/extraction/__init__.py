"""Source extraction: dependency closure, deterministic copy and provenance (docs 11)."""

from reforge_api.extraction.closure import ExtractionPlan, plan_extraction
from reforge_api.extraction.copy import (
    ExtractionResult,
    LicensePolicyViolation,
    extract_module,
)

__all__ = [
    "ExtractionPlan",
    "ExtractionResult",
    "LicensePolicyViolation",
    "extract_module",
    "plan_extraction",
]
