"""API schemas (docs 17.1)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10, max_length=200)
    display_name: str = Field(default="", max_length=200)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class UserOut(_Out):
    id: str
    email: str
    display_name: str
    account_status: str
    created_at: datetime


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = ""
    target_license: str = Field(default="PROPRIETARY", max_length=64)
    target_chassis: dict[str, Any] | None = None
    canonical_schema: dict[str, Any] | None = None


class ProjectUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    description: str | None = None


class ProjectOut(_Out):
    id: str
    name: str
    description: str
    target_license: str
    target_chassis: dict[str, Any]
    canonical_schema: dict[str, Any]
    status: str
    current_blueprint_version_id: str | None
    created_at: datetime
    updated_at: datetime


class PlanningStartRequest(BaseModel):
    idea: str = Field(min_length=3, max_length=20000)
    constraints: dict[str, str] = Field(default_factory=dict)
    repository_urls: list[str] = Field(default_factory=list, max_length=20)


class BlueprintCreateRequest(BaseModel):
    document: dict[str, Any]
    created_by: str = "user"


class BlueprintOut(_Out):
    id: str
    project_id: str
    version: int
    schema_version: str
    is_material: bool
    change_summary: dict[str, Any]
    document: dict[str, Any]
    created_by: str
    created_at: datetime


class ApprovalOut(_Out):
    id: str
    project_id: str
    approval_type: str
    status: str
    decision: str | None
    payload: dict[str, Any]
    subject_blueprint_version_id: str | None
    requested_at: datetime
    decided_at: datetime | None
    decision_comment: str | None


class ApprovalDecisionRequest(BaseModel):
    decision: str = Field(pattern="^(granted|rejected)$")
    comment: str | None = None


class DiscoveryRequest(BaseModel):
    max_candidates_per_module: int | None = None
    language: str | None = None
    repository_urls: list[str] | None = None


class RepositoryOut(_Out):
    id: str
    provider: str
    owner: str
    name: str
    canonical_url: str
    description: str
    license_spdx: str | None
    stars: int
    archived: bool
    default_branch: str
    last_metadata_sync_at: datetime | None


class CandidateOut(_Out):
    id: str
    module_id: str
    repository_id: str
    decision: str
    rank: int
    chassis_alignment: float = 0.0
    scores: dict[str, Any]
    evidence: dict[str, Any]
    decision_reason: str


class SnapshotOut(_Out):
    id: str
    repository_id: str
    commit_sha: str
    archive_digest: str
    snapshot_location: str
    file_count: int
    source_size: int
    cache_status: str
    captured_at: datetime


class AnalysisOut(_Out):
    id: str
    snapshot_id: str
    architecture_summary: str
    languages: list[Any]
    frameworks: list[Any]
    capabilities: list[Any]
    dependencies: list[Any]
    license_findings: dict[str, Any]
    integration_surfaces: list[Any] = Field(default_factory=list)
    confidence: float
    analyzer_version: str
    created_at: datetime


class BuildCreateRequest(BaseModel):
    idempotency_key: str | None = Field(default=None, max_length=200)
    auto_start: bool = True


class BuildOut(_Out):
    id: str
    project_id: str
    blueprint_version_id: str
    status: str
    current_stage: str | None
    stages: dict[str, Any]
    metrics: dict[str, Any]
    started_at: datetime | None
    completed_at: datetime | None
    failure_summary: str | None
    repair_attempts: int
    pause_requested: bool = False
    cancel_requested: bool = False


class ArtifactOut(_Out):
    id: str
    project_id: str
    build_id: str | None
    kind: str
    storage_location: str
    content_digest: str
    size_bytes: int
    metadata_json: dict[str, Any]
    created_at: datetime


class AgentTaskOut(_Out):
    id: str
    agent_type: str
    task_type: str
    status: str
    attempt: int
    error: str | None
    started_at: datetime | None
    completed_at: datetime | None


class MessageOut(BaseModel):
    message: str


class SearchRetrievalRequest(BaseModel):
    query: str
    snapshot_id: str | None = None
    limit: int = 10


class CandidateDetailOut(BaseModel):
    id: str
    module_id: str
    repository_id: str
    decision: str
    rank: int
    chassis_alignment: float = 0.0
    scores: dict[str, Any]
    evidence: dict[str, Any]
    decision_reason: str
    repository: RepositoryOut


class PlanningResultOut(BaseModel):
    workflow_id: str
    status: str
    blueprint_version_id: str | None
    version: int | None
    modules: list[str]
    requirements: int
    open_questions: list[Any] = Field(default_factory=list)


class DiscoveryResultOut(BaseModel):
    workflow_id: str | None = None
    modules: dict[str, Any] = Field(default_factory=dict)
    selection: dict[str, Any] = Field(default_factory=dict)
    budgets: dict[str, Any] = Field(default_factory=dict)
    reuse_plans: dict[str, Any] = Field(default_factory=dict)
    reuse_changes: list[dict[str, Any]] = Field(default_factory=list)
    blueprint_version_id: str | None = None
    blueprint_version: int | None = None
    requires_approval: bool = False


class BuildRetryRequest(BaseModel):
    stage: str | None = None
    auto_start: bool = True


class EmulatorLaunchRequest(BaseModel):
    platform: str | None = None
    device_id: str | None = None


class PreviewChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    history: list[dict[str, str]] = Field(default_factory=list)


class ProviderCredentialCreate(BaseModel):
    provider: str = Field(min_length=2, max_length=40)
    api_key: str = Field(min_length=8, max_length=500)
    label: str = Field(default="", max_length=120)
    base_url: str | None = Field(default=None, max_length=500)
    project_id: str | None = Field(default=None, max_length=64)
    models: dict[str, str] = Field(default_factory=dict)
    enabled: bool = True


class ProviderCredentialOut(BaseModel):
    id: str
    provider: str
    label: str
    scope: str
    project_id: str | None
    base_url: str | None
    models: dict[str, str]
    key_hint: str
    enabled: bool
    last_tested_at: datetime | None = None
    last_test_status: str | None = None
    last_test_error: str | None = None
    created_at: datetime
    updated_at: datetime


class ProviderTestResultOut(BaseModel):
    ok: bool
    provider: str
    latency_ms: int
    error: str | None = None


class ProviderPresetOut(BaseModel):
    slug: str
    label: str
    base_url: str
    default_model: str
    supports_embeddings: bool = False
    requires_base_url: bool = False


class ProviderStatusOut(BaseModel):
    byok_enabled: bool
    server_fallback_allowed: bool
    active_source: str
    active_provider: str
    active_models: dict[str, str] = Field(default_factory=dict)
    credential_id: str | None = None
    credentials: list[ProviderCredentialOut] = Field(default_factory=list)
    presets: list[ProviderPresetOut] = Field(default_factory=list)
