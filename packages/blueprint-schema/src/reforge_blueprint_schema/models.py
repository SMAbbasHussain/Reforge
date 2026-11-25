"""Pydantic models for blueprint schema version 1.0 (docs 6.4)."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

SCHEMA_VERSION = "1.0"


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
    integration_strategy: str = "source_extraction"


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
    requirements: list[Requirement] = Field(default_factory=list)
    modules: list[Module] = Field(default_factory=list)
    module_dependencies: list[ModuleDependency] = Field(default_factory=list)
    architecture: Architecture = Field(default_factory=Architecture)
    risks: list[Risk] = Field(default_factory=list)
    open_questions: list[OpenQuestion] = Field(default_factory=list)
    approval: BlueprintApproval | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)

    def module_ids(self) -> list[str]:
        return [module.id for module in self.modules]
