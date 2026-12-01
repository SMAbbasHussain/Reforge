"""Persistence model for every domain entity in docs section 5.

Deliberately no ORM relationships: queries are explicit so async sessions never
trigger implicit lazy loads (docs 19.1). JSON columns are JSONB on PostgreSQL
and JSON elsewhere so the suite can run without a database container.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from reforge_api.db import JsonType
from reforge_api.shared.time import utcnow


class Base(DeclarativeBase):
    pass


def _created() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    display_name: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    account_status: Mapped[str] = mapped_column(String(32), default="active", nullable=False)
    settings: Mapped[dict[str, Any]] = mapped_column(JsonType, default=dict, nullable=False)
    created_at: Mapped[datetime] = _created()


class AuthSession(Base):
    __tablename__ = "auth_sessions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(128), unique=True, index=True, nullable=False)
    created_at: Mapped[datetime] = _created()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    target_license: Mapped[str] = mapped_column(
        String(64), default="PROPRIETARY", nullable=False
    )
    target_chassis: Mapped[dict[str, Any]] = mapped_column(
        JsonType, default=dict, nullable=False
    )
    canonical_schema: Mapped[dict[str, Any]] = mapped_column(
        JsonType, default=dict, nullable=False
    )
    status: Mapped[str] = mapped_column(String(32), default="draft", index=True, nullable=False)
    current_blueprint_version_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class ProviderCredential(Base):
    """A bring-your-own-key LLM credential owned by a user or a project.

    Only the encrypted secret and a short display hint are persisted; the
    plaintext key is never written to the database, logs or API responses.
    """

    __tablename__ = "provider_credentials"
    __table_args__ = (
        UniqueConstraint("user_id", "provider", "scope_key", name="uq_provider_credential_scope"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    scope: Mapped[str] = mapped_column(String(16), default="user", nullable=False)
    # "user" for account-wide keys, "project:<project_id>" for project overrides.
    scope_key: Mapped[str] = mapped_column(String(80), nullable=False)
    project_id: Mapped[str | None] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True, nullable=True
    )
    provider: Mapped[str] = mapped_column(String(40), nullable=False)
    label: Mapped[str] = mapped_column(String(120), default="", nullable=False)
    encrypted_api_key: Mapped[str] = mapped_column(Text, nullable=False)
    key_hint: Mapped[str] = mapped_column(String(16), default="", nullable=False)
    base_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    model_overrides: Mapped[dict[str, Any]] = mapped_column(JsonType, default=dict, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_tested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_test_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    last_test_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class BlueprintVersion(Base):
    __tablename__ = "blueprint_versions"
    __table_args__ = (UniqueConstraint("project_id", "version", name="uq_blueprint_project_version"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    parent_version_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    document: Mapped[dict[str, Any]] = mapped_column(JsonType, default=dict, nullable=False)
    schema_version: Mapped[str] = mapped_column(String(16), default="1.0", nullable=False)
    is_material: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    change_summary: Mapped[dict[str, Any]] = mapped_column(JsonType, default=dict, nullable=False)
    created_by: Mapped[str] = mapped_column(String(32), default="agent", nullable=False)
    created_at: Mapped[datetime] = _created()


class Requirement(Base):
    __tablename__ = "requirements"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    blueprint_version_id: Mapped[str] = mapped_column(
        ForeignKey("blueprint_versions.id", ondelete="CASCADE"), index=True
    )
    key: Mapped[str] = mapped_column(String(120), nullable=False)
    type: Mapped[str] = mapped_column(String(32), default="functional", nullable=False)
    statement: Mapped[str] = mapped_column(Text, nullable=False)
    priority: Mapped[str] = mapped_column(String(32), default="should", nullable=False)
    acceptance_criteria: Mapped[list[Any]] = mapped_column(JsonType, default=list, nullable=False)
    source: Mapped[str] = mapped_column(String(32), default="user", nullable=False)
    confidence: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    approval_status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False)


class ModuleRecord(Base):
    __tablename__ = "modules"
    __table_args__ = (
        UniqueConstraint("blueprint_version_id", "key", name="uq_module_blueprint_key"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    blueprint_version_id: Mapped[str] = mapped_column(
        ForeignKey("blueprint_versions.id", ondelete="CASCADE"), index=True
    )
    key: Mapped[str] = mapped_column(String(120), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    purpose: Mapped[str] = mapped_column(Text, default="", nullable=False)
    responsibilities: Mapped[list[Any]] = mapped_column(JsonType, default=list, nullable=False)
    functional_requirements: Mapped[list[Any]] = mapped_column(JsonType, default=list, nullable=False)
    non_functional_requirements: Mapped[list[Any]] = mapped_column(JsonType, default=list, nullable=False)
    technology_constraints: Mapped[list[Any]] = mapped_column(JsonType, default=list, nullable=False)
    inputs: Mapped[dict[str, Any]] = mapped_column(JsonType, default=dict, nullable=False)
    outputs: Mapped[dict[str, Any]] = mapped_column(JsonType, default=dict, nullable=False)
    provides: Mapped[list[Any]] = mapped_column(JsonType, default=list, nullable=False)
    requires: Mapped[list[Any]] = mapped_column(JsonType, default=list, nullable=False)
    composition_strategy: Mapped[str] = mapped_column(
        String(32), default="extract", nullable=False
    )
    package_dependencies: Mapped[list[Any]] = mapped_column(
        JsonType, default=list, nullable=False
    )
    # Persisted reuse surface + integration contract approved with the blueprint.
    integration: Mapped[dict[str, Any]] = mapped_column(
        JsonType, default=dict, nullable=False
    )
    status: Mapped[str] = mapped_column(String(32), default="proposed", nullable=False)


class ModuleDependency(Base):
    __tablename__ = "module_dependencies"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    blueprint_version_id: Mapped[str] = mapped_column(
        ForeignKey("blueprint_versions.id", ondelete="CASCADE"), index=True
    )
    source_module_id: Mapped[str] = mapped_column(String(120), nullable=False)
    target_module_id: Mapped[str] = mapped_column(String(120), nullable=False)
    dependency_type: Mapped[str] = mapped_column(String(32), default="runtime", nullable=False)
    reason: Mapped[str] = mapped_column(Text, default="", nullable=False)
    interface_reference: Mapped[str | None] = mapped_column(String(200), nullable=True)
    is_optional: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class Approval(Base):
    __tablename__ = "approvals"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    workflow_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    build_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    approval_type: Mapped[str] = mapped_column(String(64), nullable=False)
    subject_artifact_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    subject_blueprint_version_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="pending", index=True, nullable=False)
    decision: Mapped[str | None] = mapped_column(String(32), nullable=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JsonType, default=dict, nullable=False)
    requested_at: Mapped[datetime] = _created()
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decided_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    decision_comment: Mapped[str | None] = mapped_column(Text, nullable=True)


class Artifact(Base):
    __tablename__ = "artifacts"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    build_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    kind: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    storage_location: Mapped[str] = mapped_column(String(500), nullable=False)
    content_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JsonType, default=dict, nullable=False)
    created_by_task_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = _created()


class AgentTask(Base):
    __tablename__ = "agent_tasks"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    workflow_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    build_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    agent_type: Mapped[str] = mapped_column(String(32), nullable=False)
    task_type: Mapped[str] = mapped_column(String(64), nullable=False)
    input_artifact_ids: Mapped[list[Any]] = mapped_column(JsonType, default=list, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False)
    attempt: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    result_artifact_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = _created()


class Workflow(Base):
    __tablename__ = "workflows"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False)
    current_node: Mapped[str | None] = mapped_column(String(120), nullable=True)
    state: Mapped[dict[str, Any]] = mapped_column(JsonType, default=dict, nullable=False)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class Build(Base):
    __tablename__ = "builds"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    blueprint_version_id: Mapped[str] = mapped_column(
        ForeignKey("blueprint_versions.id", ondelete="CASCADE")
    )
    status: Mapped[str] = mapped_column(String(32), default="pending", index=True, nullable=False)
    workspace_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    current_stage: Mapped[str | None] = mapped_column(String(64), nullable=True)
    stages: Mapped[dict[str, Any]] = mapped_column(JsonType, default=dict, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    build_manifest_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    failure_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    metrics: Mapped[dict[str, Any]] = mapped_column(JsonType, default=dict, nullable=False)
    idempotency_key: Mapped[str | None] = mapped_column(String(200), unique=True, nullable=True)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    pause_requested: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    repair_attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class IntegrationComponent(Base):
    __tablename__ = "integration_components"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    build_id: Mapped[str] = mapped_column(ForeignKey("builds.id", ondelete="CASCADE"), index=True)
    module_id: Mapped[str] = mapped_column(String(120), nullable=False)
    snapshot_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source_paths: Mapped[list[Any]] = mapped_column(JsonType, default=list, nullable=False)
    destination_paths: Mapped[list[Any]] = mapped_column(JsonType, default=list, nullable=False)
    transformation_records: Mapped[list[Any]] = mapped_column(JsonType, default=list, nullable=False)
    attribution_record_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    integration_status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False)
    created_at: Mapped[datetime] = _created()


class Repository(Base):
    __tablename__ = "repositories"
    __table_args__ = (
        UniqueConstraint("provider", "provider_repository_id", name="uq_repository_provider_id"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    provider: Mapped[str] = mapped_column(String(32), default="github", nullable=False)
    provider_repository_id: Mapped[str] = mapped_column(String(64), nullable=False)
    owner: Mapped[str] = mapped_column(String(200), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    canonical_url: Mapped[str] = mapped_column(String(500), unique=True, nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    default_branch: Mapped[str] = mapped_column(String(200), default="main", nullable=False)
    visibility: Mapped[str] = mapped_column(String(32), default="public", nullable=False)
    license_spdx: Mapped[str | None] = mapped_column(String(64), nullable=True)
    stars: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    size_kb: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    archived: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    pushed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_metadata_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JsonType, default=dict, nullable=False)
    created_at: Mapped[datetime] = _created()


class RepositorySnapshot(Base):
    __tablename__ = "repository_snapshots"
    __table_args__ = (
        UniqueConstraint("repository_id", "commit_sha", name="uq_snapshot_repo_commit"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    repository_id: Mapped[str] = mapped_column(
        ForeignKey("repositories.id", ondelete="CASCADE"), index=True
    )
    commit_sha: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    tree_sha: Mapped[str | None] = mapped_column(String(64), nullable=True)
    archive_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    snapshot_location: Mapped[str] = mapped_column(String(500), nullable=False)
    captured_at: Mapped[datetime] = _created()
    source_size: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    file_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    cache_status: Mapped[str] = mapped_column(String(32), default="cached", nullable=False)


class RepositoryAnalysis(Base):
    __tablename__ = "repository_analyses"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    snapshot_id: Mapped[str] = mapped_column(
        ForeignKey("repository_snapshots.id", ondelete="CASCADE"), index=True
    )
    analyzer_version: Mapped[str] = mapped_column(String(32), default="1.0", nullable=False)
    model_provider: Mapped[str] = mapped_column(String(64), default="fake", nullable=False)
    model_version: Mapped[str] = mapped_column(String(120), default="fake", nullable=False)
    analysis_schema_version: Mapped[str] = mapped_column(String(16), default="1.0", nullable=False)
    languages: Mapped[list[Any]] = mapped_column(JsonType, default=list, nullable=False)
    frameworks: Mapped[list[Any]] = mapped_column(JsonType, default=list, nullable=False)
    architecture_summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    capabilities: Mapped[list[Any]] = mapped_column(JsonType, default=list, nullable=False)
    entry_points: Mapped[list[Any]] = mapped_column(JsonType, default=list, nullable=False)
    public_interfaces: Mapped[list[Any]] = mapped_column(JsonType, default=list, nullable=False)
    dependencies: Mapped[list[Any]] = mapped_column(JsonType, default=list, nullable=False)
    build_commands: Mapped[list[Any]] = mapped_column(JsonType, default=list, nullable=False)
    test_commands: Mapped[list[Any]] = mapped_column(JsonType, default=list, nullable=False)
    security_findings: Mapped[list[Any]] = mapped_column(JsonType, default=list, nullable=False)
    license_findings: Mapped[dict[str, Any]] = mapped_column(JsonType, default=dict, nullable=False)
    integration_surfaces: Mapped[list[Any]] = mapped_column(JsonType, default=list, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, default=0.5, nullable=False)
    created_at: Mapped[datetime] = _created()


class CandidateEvaluation(Base):
    __tablename__ = "candidate_evaluations"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    blueprint_version_id: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    module_id: Mapped[str] = mapped_column(String(120), index=True, nullable=False)
    repository_id: Mapped[str] = mapped_column(
        ForeignKey("repositories.id", ondelete="CASCADE"), index=True
    )
    snapshot_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    chassis_alignment: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    scores: Mapped[dict[str, Any]] = mapped_column(JsonType, default=dict, nullable=False)
    evidence: Mapped[dict[str, Any]] = mapped_column(JsonType, default=dict, nullable=False)
    decision: Mapped[str] = mapped_column(String(32), default="shortlisted", nullable=False)
    decision_reason: Mapped[str] = mapped_column(Text, default="", nullable=False)
    rank: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = _created()


class DocumentChunk(Base):
    __tablename__ = "document_chunks"
    __table_args__ = (Index("ix_document_chunks_snapshot_path", "snapshot_id", "path"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    snapshot_id: Mapped[str] = mapped_column(
        ForeignKey("repository_snapshots.id", ondelete="CASCADE"), index=True
    )
    analysis_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    path: Mapped[str] = mapped_column(String(1000), nullable=False)
    language: Mapped[str] = mapped_column(String(32), default="unknown", nullable=False)
    symbol: Mapped[str | None] = mapped_column(String(300), nullable=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    search_text: Mapped[str] = mapped_column(Text, default="", nullable=False)
    embedding: Mapped[list[Any]] = mapped_column(JsonType, default=list, nullable=False)
    created_at: Mapped[datetime] = _created()


class DependencyRecord(Base):
    __tablename__ = "dependency_records"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    analysis_id: Mapped[str] = mapped_column(
        ForeignKey("repository_analyses.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(300), nullable=False)
    version_range: Mapped[str] = mapped_column(String(120), default="*", nullable=False)
    kind: Mapped[str] = mapped_column(String(32), default="runtime", nullable=False)
    origin_module: Mapped[str | None] = mapped_column(String(120), nullable=True)
    license: Mapped[str | None] = mapped_column(String(64), nullable=True)
    vulnerabilities: Mapped[list[Any]] = mapped_column(JsonType, default=list, nullable=False)


class ProviderResponse(Base):
    __tablename__ = "provider_responses"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    cache_key: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    etag: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status_code: Mapped[int] = mapped_column(Integer, default=200, nullable=False)
    body: Mapped[dict[str, Any]] = mapped_column(JsonType, default=dict, nullable=False)
    fetched_at: Mapped[datetime] = _created()
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ProviderCall(Base):
    __tablename__ = "provider_calls"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    endpoint: Mapped[str] = mapped_column(String(500), nullable=False)
    status_code: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    rate_limit_remaining: Mapped[int | None] = mapped_column(Integer, nullable=True)
    rate_limit_reset: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    duration_ms: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    project_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = _created()


class Workspace(Base):
    __tablename__ = "workspaces"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    build_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    path: Mapped[str] = mapped_column(String(1000), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="active", nullable=False)
    created_at: Mapped[datetime] = _created()


class Event(Base):
    __tablename__ = "events"

    # Monotonic integer id: SSE resume compares ids, so it must be ordered.
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[str] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), index=True, nullable=False
    )
    workflow_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    build_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    schema_version: Mapped[str] = mapped_column(String(16), default="1.0", nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JsonType, default=dict, nullable=False)
    correlation_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    published: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = _created()


class ResourceLock(Base):
    __tablename__ = "resource_locks"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    scope: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    owner: Mapped[str] = mapped_column(String(120), nullable=False)
    acquired_at: Mapped[datetime] = _created()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
