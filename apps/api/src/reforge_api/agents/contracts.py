"""Typed input/output contracts for the four consolidated agents (ADR 0008).

The durable orchestrator owns state transitions, approvals, retries and
container lifecycles. Agents are bounded workers with validated I/O; they never
schedule themselves, clone repositories or widen their own permissions.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AgentRole(StrEnum):
    PLANNER = "planner"
    RESEARCHER = "researcher"
    INTEGRATOR = "integrator"
    REVIEWER = "reviewer"


class AgentBudget(_Model):
    max_tokens: int = 60_000
    max_tool_calls: int = 40
    timeout_seconds: int = 900


class AgentInvocation(_Model):
    project_id: str
    module_id: str | None = None
    objective: str
    input_artifact_ids: list[str] = Field(default_factory=list)
    allowed_operations: list[str] = Field(default_factory=list)
    prohibited_operations: list[str] = Field(default_factory=list)
    budget: AgentBudget = Field(default_factory=AgentBudget)
    evidence_required: bool = True


class PlannerInput(AgentInvocation):
    idea: str = Field(min_length=3)
    constraints: dict[str, str] = Field(default_factory=dict)
    target_license: str = "PROPRIETARY"
    target_chassis: dict[str, Any] = Field(default_factory=dict)


class PlannerOutput(_Model):
    blueprint: dict[str, Any]
    open_questions: list[dict[str, Any]] = Field(default_factory=list)
    risks: list[dict[str, Any]] = Field(default_factory=list)
    evidence: list[str] = Field(default_factory=list)
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)


class CandidateScore(_Model):
    repository_id: str
    total: float = Field(ge=0.0, le=1.0)
    chassis_alignment: float = Field(default=0.0, ge=0.0, le=1.0)
    tier_reached: int = Field(default=0, ge=0, le=4)
    clone_approved: bool = False
    license_allowed: bool = False
    reasons: list[str] = Field(default_factory=list)


class ResearcherInput(AgentInvocation):
    module: dict[str, Any]
    target_license: str = "PROPRIETARY"
    target_chassis: dict[str, Any] = Field(default_factory=dict)
    composition_strategy: str = "extract"
    max_queries: int = 6
    max_api_inspections: int = 24
    max_clones_per_module: int = 1


class ResearcherOutput(_Model):
    candidates: list[CandidateScore] = Field(default_factory=list)
    recommended_repository_id: str | None = None
    requires_approval: bool = True
    funnel: dict[str, int] = Field(default_factory=dict)
    evidence: list[str] = Field(default_factory=list)


class IntegratorInput(AgentInvocation):
    module_id: str
    composition_strategy: str
    workspace_path: str
    error_report: str = ""
    canonical_models: list[str] = Field(default_factory=list)
    attempt: int = 1


class IntegratorOutput(_Model):
    patch: str = ""
    changed_paths: list[str] = Field(default_factory=list)
    explanation: str = ""
    remaining_failures: list[str] = Field(default_factory=list)
    converged: bool = False


class ReviewerFinding(_Model):
    severity: Literal["info", "low", "medium", "high", "critical"] = "info"
    category: str = "architecture"
    path: str | None = None
    message: str


class ReviewerInput(AgentInvocation):
    workspace_path: str
    diff: str = ""
    build_manifest: dict[str, Any] = Field(default_factory=dict)
    target_chassis: dict[str, Any] = Field(default_factory=dict)


class ReviewerOutput(_Model):
    verdict: Literal["pass", "needs_changes", "fail"] = "pass"
    findings: list[ReviewerFinding] = Field(default_factory=list)
    attribution_complete: bool = False
    architecture_conformant: bool = False


class PipelineStage(StrEnum):
    """Deterministic, non-agentic stages owned by the orchestrator."""

    GIT_ACQUISITION = "git_acquisition"
    COMMIT_PINNING = "commit_pinning"
    LICENSE_SCAN = "license_scan"
    AST_CLOSURE = "ast_closure"
    VULNERABILITY_SCAN = "vulnerability_scan"
    STATIC_CHECKS = "static_checks"
    SANDBOX_BUILD = "sandbox_build"
    MANIFEST = "manifest"


class PipelineStageContract(_Model):
    stage: PipelineStage
    description: str
    input_model: str
    output_model: str
    idempotent: bool = True
    uses_llm: bool = False


class StageInvocation(_Model):
    """Typed envelope passed to a deterministic pipeline activity."""

    stage: PipelineStage
    project_id: str
    build_id: str | None = None
    workspace_path: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)


class StageResult(_Model):
    """Typed result of a deterministic activity; never free-form agent prose."""

    stage: PipelineStage
    status: Literal["succeeded", "failed", "skipped"] = "succeeded"
    artifact_ids: list[str] = Field(default_factory=list)
    payload: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None


PIPELINE_IO: dict[PipelineStage, tuple[type[BaseModel], type[BaseModel]]] = {
    stage: (StageInvocation, StageResult) for stage in PipelineStage
}


PIPELINE_CONTRACTS: dict[PipelineStage, PipelineStageContract] = {
    PipelineStage.GIT_ACQUISITION: PipelineStageContract(
        stage=PipelineStage.GIT_ACQUISITION,
        description="Shallow clone a pinned repository into an isolated snapshot directory.",
        input_model="Repository + commit_sha",
        output_model="RepositorySnapshot",
    ),
    PipelineStage.COMMIT_PINNING: PipelineStageContract(
        stage=PipelineStage.COMMIT_PINNING,
        description="Resolve the provider head to an immutable commit and archive digest.",
        input_model="Repository + ref",
        output_model="CommitMetadata",
    ),
    PipelineStage.LICENSE_SCAN: PipelineStageContract(
        stage=PipelineStage.LICENSE_SCAN,
        description="Detect SPDX licenses and apply the deterministic compatibility matrix.",
        input_model="target_license + candidate_licenses + composition_strategy",
        output_model="LicenseDecision",
    ),
    PipelineStage.AST_CLOSURE: PipelineStageContract(
        stage=PipelineStage.AST_CLOSURE,
        description="Resolve the TypeScript module closure with the compiler API.",
        input_model="repository path + tsconfig + entry points",
        output_model="ExtractionPlan",
    ),
    PipelineStage.VULNERABILITY_SCAN: PipelineStageContract(
        stage=PipelineStage.VULNERABILITY_SCAN,
        description="Run dependency and secret scanners; findings are evidence, not prompts.",
        input_model="lockfile + workspace files",
        output_model="ValidationReport",
    ),
    PipelineStage.STATIC_CHECKS: PipelineStageContract(
        stage=PipelineStage.STATIC_CHECKS,
        description="Typecheck and lint inside the air-gapped sandbox.",
        input_model="workspace path",
        output_model="ValidationReport",
    ),
    PipelineStage.SANDBOX_BUILD: PipelineStageContract(
        stage=PipelineStage.SANDBOX_BUILD,
        description="Two-phase dependency fetch then air-gapped build and tests.",
        input_model="workspace path + phase",
        output_model="ValidationReport",
    ),
    PipelineStage.MANIFEST: PipelineStageContract(
        stage=PipelineStage.MANIFEST,
        description="Write BUILD_MANIFEST.json with provenance, metrics and validation.",
        input_model="provenance + validation + composition metrics",
        output_model="BuildManifest",
    ),
}


AGENT_CONTRACTS: dict[AgentRole, tuple[type[BaseModel], type[BaseModel]]] = {
    AgentRole.PLANNER: (PlannerInput, PlannerOutput),
    AgentRole.RESEARCHER: (ResearcherInput, ResearcherOutput),
    AgentRole.INTEGRATOR: (IntegratorInput, IntegratorOutput),
    AgentRole.REVIEWER: (ReviewerInput, ReviewerOutput),
}


def parse_agent_input(role: AgentRole | str, payload: dict[str, Any]) -> BaseModel:
    input_model, _ = AGENT_CONTRACTS[AgentRole(role)]
    return input_model.model_validate(payload)


def parse_agent_output(role: AgentRole | str, payload: dict[str, Any]) -> BaseModel:
    _, output_model = AGENT_CONTRACTS[AgentRole(role)]
    return output_model.model_validate(payload)
