"""Pydantic models for blueprint schema version 1.1 (docs 5, 6.4, 11).

Schema 1.1 makes the composition policy explicit: every module selects one of
four composition strategies, every blueprint declares the SPDX license of the
target application, and the target chassis plus canonical schema are first-class
contracts rather than prompt conventions.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

SCHEMA_VERSION = "1.1"

DEFAULT_TARGET_LICENSE = "PROPRIETARY"


class RequirementType(StrEnum):
    FUNCTIONAL = "functional"
    NON_FUNCTIONAL = "non_functional"
    CONSTRAINT = "constraint"
    PREFERENCE = "preference"


class RequirementSource(StrEnum):
    USER = "user"
    INFERRED = "inferred"
    AGENT_PROPOSED = "agent_proposed"


class ApprovalStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class ModuleStatus(StrEnum):
    PROPOSED = "proposed"
    PLANNED = "planned"
    SELECTED = "selected"
    INTEGRATED = "integrated"
    DEFERRED = "deferred"
    FAILED = "failed"


class Severity(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class CompositionStrategy(StrEnum):
    """The four-tier composition spectrum (ADR 0004)."""

    PACKAGE = "package"
    EXTRACT = "extract"
    ADAPT_PATTERN = "adapt_pattern"
    GENERATE = "generate"


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", use_enum_values=True)


class AcceptanceCriterion(_Model):
    id: str = Field(min_length=1, max_length=120)
    statement: str = Field(min_length=1)


class ProjectSection(_Model):
    name: str = Field(min_length=1, max_length=200)
    description: str = ""
    targets: list[str] = Field(default_factory=lambda: ["web"])
    constraints: dict[str, str] = Field(default_factory=dict)


class Requirement(_Model):
    id: str = Field(min_length=1, max_length=120)
    type: RequirementType = RequirementType.FUNCTIONAL
    statement: str = Field(min_length=1)
    priority: str = "should"
    acceptance_criteria: list[AcceptanceCriterion] = Field(default_factory=list)
    source: RequirementSource = RequirementSource.USER
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    approval_status: ApprovalStatus = ApprovalStatus.PENDING


class ModuleContract(_Model):
    """Canonical contract for one module (docs 12.1)."""

    interfaces: list[str] = Field(default_factory=list)
    inputs: dict[str, str] = Field(default_factory=dict)
    outputs: dict[str, str] = Field(default_factory=dict)
    errors: list[str] = Field(default_factory=list)
    events: list[str] = Field(default_factory=list)
    config: list[str] = Field(default_factory=list)


class IntegrationMode(StrEnum):
    """The upstream reuse surface a module is composed from (Part 1 priority)."""

    HOSTED_API = "hosted_api"
    SDK = "sdk"
    PACKAGE = "package"
    SERVICE = "service"
    SOURCE = "source"
    NONE = "none"


class IntegrationEnvVar(_Model):
    """One environment variable the integration contract requires at runtime."""

    name: str = Field(min_length=1, max_length=120, pattern=r"^[A-Z][A-Z0-9_]*$")
    required: bool = True
    description: str = ""
    secret: bool = False


class ModuleIntegration(_Model):
    """Persisted, approval-bound integration contract for one module.

    The contract is produced by reuse evaluation *before* the blueprint is
    approved and consumed verbatim by build orchestration, so no code path can
    silently replace an available reuse surface with generated code.
    """

    mode: IntegrationMode
    priority: int = Field(default=6, ge=1, le=6)
    repository_url: str | None = None
    repository_id: str | None = None
    license_spdx: str | None = None
    dependency_name: str | None = None
    dependency_version: str | None = None
    base_url: str | None = None
    auth: str = "none"
    env_vars: list[IntegrationEnvVar] = Field(default_factory=list)
    service: dict[str, str] = Field(default_factory=dict)
    attribution_required: bool = False
    reason: str = ""
    evidence: list[str] = Field(default_factory=list)
    # Only set when mode is ``none``: the recorded, explicit reason generation
    # is the correct choice for this module.
    generated_reason: str | None = None


class Module(_Model):
    id: str = Field(min_length=1, max_length=120)
    name: str = Field(min_length=1, max_length=200)
    purpose: str = ""
    responsibilities: list[str] = Field(default_factory=list)
    functional_requirements: list[str] = Field(default_factory=list)
    non_functional_requirements: list[str] = Field(default_factory=list)
    technology_constraints: list[str] = Field(default_factory=list)
    provides: list[str] = Field(default_factory=list)
    requires: list[str] = Field(default_factory=list)
    candidate_repository_ids: list[str] = Field(default_factory=list)
    # Mandatory: no module may be composed without choosing a tier.
    composition_strategy: CompositionStrategy
    # Runtime packages a `package` module is allowed to install. Ignored by
    # extraction, which records external packages from the closure instead.
    package_dependencies: list[str] = Field(default_factory=list)
    # Reuse surface + integration contract chosen during pre-approval evaluation.
    # ``None`` means the module predates reuse planning; build then honours the
    # declared strategy instead of inventing a contract.
    integration: ModuleIntegration | None = None
    status: ModuleStatus = ModuleStatus.PROPOSED
    contract: ModuleContract | None = None


class ModuleDependency(_Model):
    source_module_id: str = Field(min_length=1)
    target_module_id: str = Field(min_length=1)
    dependency_type: str = "runtime"
    reason: str = ""
    interface_reference: str | None = None
    is_optional: bool = False


class Architecture(_Model):
    stack: dict[str, str] = Field(default_factory=dict)
    directory_structure: list[str] = Field(default_factory=list)
    data_models: list[str] = Field(default_factory=list)
    interfaces: list[str] = Field(default_factory=list)
    integration_strategy: str = "composition_spectrum"


class TargetChassis(_Model):
    """The opinionated golden stack every module must conform to (ADR 0005)."""

    name: str = "reforge-golden-stack"
    language: str = "typescript"
    runtime: str = "node"
    framework: str = "nextjs-app-router"
    orm: str = "drizzle"
    database: str = "postgresql"
    validation: str = "zod"
    styling: str = "tailwind"
    ui_primitives: str = "radix-shadcn"
    package_manager: str = "npm"
    allowed_http_frameworks: list[str] = Field(
        default_factory=lambda: ["nextjs-app-router"]
    )
    allowed_orms: list[str] = Field(default_factory=lambda: ["drizzle"])
    allowed_css_frameworks: list[str] = Field(default_factory=lambda: ["tailwind"])
    allowed_validation_libraries: list[str] = Field(default_factory=lambda: ["zod"])


class CanonicalField(_Model):
    name: str = Field(min_length=1, max_length=120)
    type: str = Field(default="string", max_length=200)
    nullable: bool = False
    description: str = ""


class CanonicalEntity(_Model):
    name: str = Field(min_length=1, max_length=120)
    table: str = Field(min_length=1, max_length=120)
    fields: list[CanonicalField] = Field(default_factory=list)
    repository_interface: str = Field(min_length=1, max_length=200)


class CanonicalSchema(_Model):
    """One unified persistence contract owned by the target application."""

    database: str = "postgresql"
    orm: str = "drizzle"
    migration_strategy: str = "generated"
    entities: list[CanonicalEntity] = Field(default_factory=list)
    repository_ports: list[str] = Field(default_factory=list)


class Risk(_Model):
    id: str = Field(min_length=1, max_length=120)
    description: str = Field(min_length=1)
    severity: Severity = Severity.MEDIUM
    mitigation: str = ""


class OpenQuestion(_Model):
    id: str = Field(min_length=1, max_length=120)
    question: str = Field(min_length=1)
    blocking: bool = False
    answer: str | None = None


class Approval(_Model):
    status: ApprovalStatus = ApprovalStatus.PENDING
    decided_by: str | None = None
    decided_at: datetime | None = None
    comment: str | None = None


class BlueprintApproval(_Model):
    version: int = 1
    approval: Approval = Field(default_factory=Approval)


class Blueprint(_Model):
    schema_version: str = SCHEMA_VERSION
    project: ProjectSection
    # SPDX identifier or PROPRIETARY. Never inferred from upstream licenses.
    target_license: str = Field(min_length=1, max_length=64)
    target_chassis: TargetChassis = Field(default_factory=TargetChassis)
    canonical_schema: CanonicalSchema = Field(default_factory=CanonicalSchema)
    requirements: list[Requirement] = Field(default_factory=list)
    modules: list[Module] = Field(default_factory=list)
    module_dependencies: list[ModuleDependency] = Field(default_factory=list)
    architecture: Architecture = Field(default_factory=Architecture)
    risks: list[Risk] = Field(default_factory=list)
    open_questions: list[OpenQuestion] = Field(default_factory=list)
    approval: BlueprintApproval | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("target_license")
    @classmethod
    def _normalize_target_license(cls, value: str) -> str:
        candidate = value.strip()
        if candidate.lower() == "proprietary":
            return DEFAULT_TARGET_LICENSE
        if candidate.lower() in {"noassertion", "unknown", "none", ""}:
            raise ValueError("target_license must be a concrete SPDX identifier or PROPRIETARY")
        return candidate

    def module_ids(self) -> list[str]:
        return [module.id for module in self.modules]
