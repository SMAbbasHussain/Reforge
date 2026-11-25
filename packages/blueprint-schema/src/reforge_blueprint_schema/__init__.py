"""Structured, versioned application blueprint (docs 5.3, 6.4, 15.4)."""

from reforge_blueprint_schema.codegen import generate_typescript, write_typescript
from reforge_blueprint_schema.models import (
    SCHEMA_VERSION,
    AcceptanceCriterion,
    Approval,
    ApprovalStatus,
    Architecture,
    Blueprint,
    BlueprintApproval,
    Module,
    ModuleContract,
    ModuleDependency,
    ModuleStatus,
    OpenQuestion,
    ProjectSection,
    Requirement,
    RequirementSource,
    RequirementType,
    Risk,
    Severity,
)
from reforge_blueprint_schema.validation import (
    BlueprintValidationError,
    topological_order,
    validate_blueprint,
)
from reforge_blueprint_schema.versioning import BlueprintDiff, diff_blueprints, is_material

__all__ = [
    "SCHEMA_VERSION",
    "AcceptanceCriterion",
    "Approval",
    "ApprovalStatus",
    "Architecture",
    "Blueprint",
    "BlueprintApproval",
    "BlueprintDiff",
    "BlueprintValidationError",
    "Module",
    "ModuleContract",
    "ModuleDependency",
    "ModuleStatus",
    "OpenQuestion",
    "ProjectSection",
    "Requirement",
    "RequirementSource",
    "RequirementType",
    "Risk",
    "Severity",
    "diff_blueprints",
    "generate_typescript",
    "is_material",
    "topological_order",
    "validate_blueprint",
    "write_typescript",
]
