"""Build Mode orchestration (docs 13, 15, 20, 24).

Stages are durable: each one records its status on the build row, so a worker
restart or an explicit resume continues from the first incomplete stage.
Cancellation and pause are cooperative and checked at every stage boundary.
"""

from __future__ import annotations

import asyncio
import io
import json
import time
import uuid
import zipfile
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from reforge_blueprint_schema import Blueprint, topological_order, validate_blueprint
from reforge_observability import bind_context, get_logger, metrics
from reforge_provenance import (
    FileProvenance,
    GeneratedFile,
    IntegrationProvenance,
    TransformationRecord,
    ValidationSummary,
    build_manifest,
    composition_metrics,
    render_third_party_notices,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from reforge_api.agents.base import finish_task, start_task
from reforge_api.agents.contracts import IntegratorInput, ReviewerInput
from reforge_api.agents.discovery import DiscoveryAgent, DiscoveryBudget, selection_output
from reforge_api.agents.integrator import IntegratorAgent
from reforge_api.agents.planning import normalize_repository_urls
from reforge_api.agents.reviewer import ReviewerAgent
from reforge_api.compatibility.app_generator import verify_and_align_app, write_runnable_app
from reforge_api.compatibility.contracts import write_contracts
from reforge_api.compatibility.dependencies import (
    detect_conflicts,
    edges_from_analyses,
    merged_dependencies,
)
from reforge_api.compatibility.integration import (
    integration_order,
    write_adapters,
    write_app_scaffold,
)
from reforge_api.db import session_scope
from reforge_api.domain.approvals import (
    has_granted_approval,
    request_approval,
    require_approved_blueprint,
)
from reforge_api.domain.artifacts import put_artifact, read_artifact
from reforge_api.domain.blueprints import get_version, load_document
from reforge_api.domain.enums import (
    BUILD_PIPELINE_VERSION,
    STAGE_ORDER,
    AgentType,
    ApprovedStage,
    BuildStage,
    BuildStatus,
    CandidateDecision,
    IntegrationStatus,
    ProjectStatus,
)
from reforge_api.domain.models import (
    Approval,
    Artifact,
    BlueprintVersion,
    Build,
    CandidateEvaluation,
    IntegrationComponent,
    Project,
    Repository,
    RepositoryAnalysis,
    RepositorySnapshot,
    Workspace,
)
from reforge_api.domain.projects import transition_project
from reforge_api.domain.state_machine import assert_build_transition
from reforge_api.events.bus import publish
from reforge_api.events.types import EventType
from reforge_api.execution.cleanup import cleanup_workspace
from reforge_api.execution.sandbox import SandboxManager, get_sandbox
from reforge_api.execution.test_runner import (
    CheckResult,
    ValidationReport,
    redact_secrets,
    run_sandbox_check,
    run_validation,
)
from reforge_api.execution.workspaces import create_workspace, resolve_workspace, workspace_checkpoint
from reforge_api.extraction.closure import ExtractionPlan, plan_extraction
from reforge_api.extraction.composition import (
    CompositionResult,
    compose_integration,
    compose_module,
)
from reforge_api.extraction.copy import ExtractionResult, LicensePolicyViolation, extract_module
from reforge_api.extraction.typescript import analyze_typescript_texts
from reforge_api.intelligence.analysis import analyze_snapshot, latest_analysis
from reforge_api.intelligence.snapshots import acquire_snapshot, read_snapshot_files
from reforge_api.providers import get_repository_provider
from reforge_api.providers.github import RepositoryProvider
from reforge_api.providers.llm.base import LLMProvider
from reforge_api.security.injection import scan_untrusted_files
from reforge_api.security.policies import build_mode
from reforge_api.settings import Settings, get_settings
from reforge_api.shared.errors import Conflict, NotFound, ReforgeError
from reforge_api.shared.time import utcnow
from reforge_api.workflows.discovery import consolidate_user_repository_evaluations

log = get_logger(__name__)


class BuildPaused(Exception):
    """Raised at a stage boundary when the operator asked to pause."""


class BuildCancelled(Exception):
    """Raised at a stage boundary when the operator asked to cancel."""


class ApprovalBlocked(BuildPaused):
    def __init__(self, approval_id: str, reason: str) -> None:
        super().__init__(reason)
        self.approval_id = approval_id


class BuildValidationError(ReforgeError):
    status_code = 422
    code = "validation_failed"


@dataclass
class ModuleSelection:
    module_id: str
    repository: Repository
    evaluation: CandidateEvaluation
    snapshot: RepositorySnapshot | None = None
    analysis: RepositoryAnalysis | None = None


@dataclass
class BuildContext:
    db: AsyncSession
    build: Build
    project: Project
    version: BlueprintVersion
    blueprint: Blueprint
    workspace: Workspace
    root: Path
    settings: Settings
    llm: LLMProvider
    provider: RepositoryProvider
    sandbox: SandboxManager
    selections: dict[str, ModuleSelection] = field(default_factory=dict)
    plans: dict[str, ExtractionPlan] = field(default_factory=dict)
    texts: dict[str, dict[str, str]] = field(default_factory=dict)
    extractions: dict[str, ExtractionResult] = field(default_factory=dict)
    generated: dict[str, CompositionResult] = field(default_factory=dict)
    ts_closures: dict[str, Any] = field(default_factory=dict)
    injection_findings: list[dict[str, str]] = field(default_factory=list)
    deferred: list[str] = field(default_factory=list)
    artifacts: dict[str, str] = field(default_factory=dict)
    dependencies: dict[str, str] = field(default_factory=dict)
    conflicts: list[dict[str, Any]] = field(default_factory=list)
    validation: ValidationReport | None = None
    integration_plans: dict[str, dict[str, Any]] = field(default_factory=dict)
    product_verification: dict[str, Any] = field(default_factory=dict)
    cleanup_report: dict[str, Any] = field(default_factory=dict)
    # Live per-stage detail streamed to the UI via stage events and persisted
    # into build.stages[stage]["detail"] when the stage finishes.
    stage_detail: dict[str, Any] = field(default_factory=dict)


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


_JS_FRAMEWORK_LANGUAGES: dict[str, str] = {
    "next.js": "typescript",
    "express": "typescript",
    "fastify": "typescript",
    "nestjs": "typescript",
    "hono": "typescript",
    "remix": "typescript",
    "sveltekit": "typescript",
    "vue": "typescript",
    "svelte": "typescript",
}


def _discovery_language(stack: dict[str, Any], target_chassis: Any) -> str:
    """Language used for discovery search/filtering.

    The scaffold and integration chassis decide the real implementation
    language; when the chassis framework is a JavaScript stack, searching with
    a different ``stack.language`` (e.g. a planning quirk of "python") rejects
    every usable TypeScript/JavaScript library at tier 1.
    """
    from reforge_api.discovery.strategies import framework_hint

    stack_language = str((stack or {}).get("language") or "").strip()
    # Chassis framework values can be verbose ("Fastify (REST API layer, ...)").
    # Normalize to the leading token before alias lookup.
    framework_raw = str(framework_hint(target_chassis) or "").strip().lower()
    framework = framework_raw.split()[0].strip(",()") if framework_raw else ""
    chassis_language = _JS_FRAMEWORK_LANGUAGES.get(framework)
    if chassis_language and stack_language.lower() not in {"typescript", "javascript"}:
        return chassis_language
    return stack_language


def _llm_generation_timeouts(ctx: BuildContext) -> tuple[float, float]:
    """Scale UI-generation LLM timeouts to the configured endpoint latency.

    Returns `(generation_timeout, verdict_timeout)` in seconds. Cloud defaults
    (45s/22s) silently time out on local endpoints serving 70-80 tok/s, which
    used to make product-verification repair a no-op.
    """
    budget = max(60.0, float(ctx.settings.llm_timeout_seconds))
    generation = min(budget * 0.75, max(90.0, budget * 0.5))
    verdict = min(budget * 0.25, max(60.0, budget * 0.2))
    return generation, verdict


def _stage_entry(build: Build, stage: BuildStage) -> dict[str, Any]:
    return dict((build.stages or {}).get(stage.value) or {})


async def _set_stage(
    db: AsyncSession, build: Build, stage: BuildStage, status: str, **extra: Any
) -> None:
    stages = dict(build.stages or {})
    entry = {**stages.get(stage.value, {}), "status": status, **extra}
    stages[stage.value] = entry
    build.stages = stages
    build.current_stage = stage.value
    await db.flush()


async def _check_control(ctx: BuildContext) -> None:
    await ctx.db.refresh(ctx.build)
    if ctx.build.cancel_requested:
        raise BuildCancelled()
    if ctx.build.pause_requested:
        raise BuildPaused()


async def _execute_stage(
    ctx: BuildContext, stage: BuildStage, handler: Callable[[BuildContext], Awaitable[None]]
) -> None:
    attempts = 0
    while True:
        await _check_control(ctx)
        attempts += 1
        ctx.stage_detail = {}
        await _set_stage(
            ctx.db,
            ctx.build,
            stage,
            BuildStatus.RUNNING.value,
            attempts=attempts,
            started_at=_now_iso(),
        )
        await publish(
            ctx.db,
            project_id=ctx.project.id,
            event_type=EventType.BUILD_STAGE_STARTED,
            payload={"stage": stage.value, "attempt": attempts, "detail": dict(ctx.stage_detail)},
            build_id=ctx.build.id,
        )
        await ctx.db.commit()
        started = time.perf_counter()
        try:
            await handler(ctx)
        except (BuildPaused, BuildCancelled):
            await _set_stage(
                ctx.db,
                ctx.build,
                stage,
                BuildStatus.RUNNING.value,
                detail=dict(ctx.stage_detail),
            )
            await ctx.db.commit()
            raise
        except Exception as exc:
            await _set_stage(
                ctx.db,
                ctx.build,
                stage,
                BuildStatus.FAILED.value,
                error=str(exc)[:2000],
                failed_at=_now_iso(),
                detail=dict(ctx.stage_detail),
            )
            await ctx.db.commit()
            metrics.increment("build.stage", stage=stage.value, outcome="failed")
            log.warning("build_stage_failed", stage=stage.value, attempt=attempts, error=str(exc))
            if attempts >= ctx.settings.build_stage_max_attempts:
                raise
            await asyncio.sleep(0.05)
            continue

        await _set_stage(
            ctx.db,
            ctx.build,
            stage,
            BuildStatus.COMPLETED.value,
            completed_at=_now_iso(),
        )
        duration_ms = round((time.perf_counter() - started) * 1000, 1)
        await publish(
            ctx.db,
            project_id=ctx.project.id,
            event_type=EventType.BUILD_STAGE_COMPLETED,
            payload={
                "stage": stage.value,
                "attempts": attempts,
                "duration_ms": duration_ms,
                "detail": dict(ctx.stage_detail),
            },
            build_id=ctx.build.id,
        )
        await _set_stage(
            ctx.db,
            ctx.build,
            stage,
            BuildStatus.COMPLETED.value,
            duration_ms=duration_ms,
            detail=dict(ctx.stage_detail),
        )
        await ctx.db.commit()
        metrics.increment("build.stage", stage=stage.value, outcome="completed")
        metrics.observe("build.stage.duration_ms", duration_ms, stage=stage.value)
        log.info("build_stage_completed", stage=stage.value, duration_ms=duration_ms)
        return


def _check_progress_tracker(ctx: BuildContext, stage_value: str) -> Callable[[dict[str, Any]], Awaitable[None]]:
    """Build a progress callback that streams per-check validation status live.

    Each callback invocation updates ``ctx.stage_detail`` (surfaced in the stage
    tile) and publishes a TEST_STARTED / TEST_PASSED / TEST_FAILED event so the
    SSE stream reaches the UI while the stage is still running.
    """

    async def progress(info: dict[str, Any]) -> None:
        status = str(info.get("status") or "")
        checks = [c for c in (ctx.stage_detail.get("checks") or []) if c.get("check") != info.get("check")]
        checks.append(info)
        ctx.stage_detail["checks"] = checks
        ctx.stage_detail["current_check"] = info.get("check") if status == "started" else None
        ctx.stage_detail["checks_passed"] = sum(1 for c in checks if c.get("status") == "passed")
        ctx.stage_detail["checks_failed"] = sum(1 for c in checks if c.get("status") == "failed")
        event_type = (
            EventType.TEST_STARTED
            if status == "started"
            else EventType.TEST_PASSED
            if status == "passed"
            else EventType.TEST_FAILED
        )
        await publish(
            ctx.db,
            project_id=ctx.project.id,
            event_type=event_type,
            payload={"stage": stage_value, **info},
            build_id=ctx.build.id,
        )
        # Commit so the transactional-outbox event reaches SSE listeners while
        # the stage handler is still executing.
        await ctx.db.commit()

    return progress


async def start_build(
    db: AsyncSession, project: Project, *, idempotency_key: str | None = None
) -> Build:
    version = await require_approved_blueprint(db, project)

    if idempotency_key:
        existing = (
            await db.execute(select(Build).where(Build.idempotency_key == idempotency_key))
        ).scalar_one_or_none()
        if existing is not None:
            return existing

    active = (
        await db.execute(
            select(Build).where(
                Build.project_id == project.id,
                Build.status.in_(
                    [BuildStatus.PENDING.value, BuildStatus.RUNNING.value, BuildStatus.PAUSED.value]
                ),
            )
        )
    ).scalars().first()
    if active is not None:
        raise Conflict(
            "a build is already active for this project", details={"build_id": active.id}
        )

    build = Build(
        id=f"bld_{uuid.uuid4().hex}",
        project_id=project.id,
        blueprint_version_id=version.id,
        status=BuildStatus.PENDING.value,
        stages={},
        metrics={
            "pipeline_version": BUILD_PIPELINE_VERSION,
            "stage_plan": [stage.value for stage in STAGE_ORDER],
        },
        idempotency_key=idempotency_key,
    )
    db.add(build)
    await db.flush()
    if project.status == ProjectStatus.APPROVED.value:
        await transition_project(db, project, ProjectStatus.BUILDING, reason="build started")
    await publish(
        db,
        project_id=project.id,
        event_type=EventType.BUILD_STARTED,
        payload={"build_id": build.id, "blueprint_version_id": version.id},
        build_id=build.id,
    )
    return build


def schedule_build(
    build_id: str, *, resume_from_stage: BuildStage | str | None = None
) -> asyncio.Task[None]:
    """Run a build in the background with its own session."""

    async def _runner() -> None:
        failure: Exception | None = None
        async with session_scope() as session:
            try:
                await run_build(session, build_id, resume_from_stage=resume_from_stage)
            except Exception as exc:  # pragma: no cover - defensive
                failure = exc
                log.exception("build_runner_crashed", build_id=build_id, error=str(exc))
        if failure is not None:
            # A crash before the stage loop (workspace setup, provider wiring)
            # must still terminate the build, otherwise it stays pending forever.
            await _fail_crashed_build(build_id, failure)

    return asyncio.create_task(_runner())


async def _fail_crashed_build(build_id: str, exc: Exception) -> None:  # pragma: no cover - defensive
    try:
        async with session_scope() as session:
            build = await session.get(Build, build_id)
            if build is None or build.status in {
                BuildStatus.COMPLETED.value,
                BuildStatus.CANCELLED.value,
                BuildStatus.FAILED.value,
            }:
                return
            build.status = BuildStatus.FAILED.value
            build.completed_at = utcnow()
            error_detail = str(exc) or type(exc).__name__
            build.failure_summary = f"build runner crashed: {error_detail}"[:2000]
            project = await session.get(Project, build.project_id)
            if project is not None and project.status in {
                ProjectStatus.BUILDING.value,
                ProjectStatus.TESTING.value,
            }:
                await transition_project(
                    session, project, ProjectStatus.FAILED, reason="build runner crashed"
                )
            await publish(
                session,
                project_id=build.project_id,
                event_type=EventType.BUILD_FAILED,
                payload={
                    "build_id": build.id,
                    "stage": build.current_stage,
                    "error": str(exc)[:500],
                },
                build_id=build.id,
            )
            await session.commit()
    except Exception:
        log.exception("build_crash_cleanup_failed", build_id=build_id)


def _first_incomplete_stage(build: Build) -> BuildStage:
    stages = build.stages or {}
    for stage in STAGE_ORDER:
        entry = stages.get(stage.value) or {}
        if entry.get("status") != BuildStatus.COMPLETED.value:
            return stage
    return STAGE_ORDER[0]


async def _rehydrate_context(ctx: BuildContext) -> None:
    """Restore in-memory BuildContext from durable DB rows and artifacts when resuming."""
    for module in ctx.blueprint.modules:
        evaluation = (
            await ctx.db.execute(
                select(CandidateEvaluation)
                .where(
                    CandidateEvaluation.blueprint_version_id == ctx.version.id,
                    CandidateEvaluation.module_id == module.id,
                )
                .order_by(CandidateEvaluation.rank)
            )
        ).scalars().first()
        if evaluation is None:
            continue
        repository = await ctx.db.get(Repository, evaluation.repository_id)
        if repository is None:
            continue
        snapshot = (
            await ctx.db.get(RepositorySnapshot, evaluation.snapshot_id)
            if evaluation.snapshot_id
            else None
        )
        analysis = await latest_analysis(ctx.db, snapshot.id) if snapshot is not None else None
        ctx.selections[module.id] = ModuleSelection(
            module_id=module.id,
            repository=repository,
            evaluation=evaluation,
            snapshot=snapshot,
            analysis=analysis,
        )

    artifacts = (
        await ctx.db.execute(
            select(Artifact)
            .where(Artifact.build_id == ctx.build.id)
            .order_by(Artifact.created_at.asc())
        )
    ).scalars().all()
    for artifact in artifacts:
        ctx.artifacts[artifact.kind] = artifact.id
        if artifact.kind.startswith("extraction-"):
            module_id = artifact.kind.removeprefix("extraction-")
            try:
                payload = json.loads((await read_artifact(artifact)).decode("utf-8"))
                ctx.extractions[module_id] = ExtractionResult(
                    module_id=module_id,
                    destination_root=str(ctx.root),
                    files=list(payload.get("files") or []),
                    skipped=list(payload.get("skipped") or []),
                    file_provenance=[
                        FileProvenance.model_validate(item)
                        for item in (payload.get("provenance") or payload.get("file_provenance") or [])
                    ],
                    transformations=[
                        TransformationRecord.model_validate(item)
                        for item in payload.get("transformations") or []
                    ],
                )
            except Exception as exc:
                log.warning("rehydrate_extraction_failed", kind=artifact.kind, error=str(exc))
        elif artifact.kind.startswith("composition-"):
            module_id = artifact.kind.removeprefix("composition-")
            try:
                payload = json.loads((await read_artifact(artifact)).decode("utf-8"))
                ctx.generated[module_id] = CompositionResult(
                    module_id=module_id,
                    strategy=str(payload.get("strategy") or "generate"),
                    mode=payload.get("mode"),
                    integration=dict(payload.get("integration") or {}),
                    env_vars=list(payload.get("env_vars") or []),
                    dependency=payload.get("dependency"),
                    service=dict(payload.get("service") or {}),
                    attribution=payload.get("attribution"),
                    files=list(payload.get("files") or []),
                    generated_files=[
                        GeneratedFile.model_validate(item)
                        for item in payload.get("generated_files") or []
                    ],
                    transformations=[
                        TransformationRecord.model_validate(item)
                        for item in payload.get("transformations") or []
                    ],
                    notes=list(payload.get("notes") or []),
                )
            except Exception as exc:
                log.warning("rehydrate_composition_failed", kind=artifact.kind, error=str(exc))


async def run_build(
    db: AsyncSession,
    build_id: str,
    *,
    sandbox: SandboxManager | None = None,
    llm: LLMProvider | None = None,
    provider: RepositoryProvider | None = None,
    resume_from_stage: BuildStage | str | None = None,
) -> Build:
    build = await db.get(Build, build_id)
    if build is None:
        raise NotFound(f"build {build_id} does not exist")
    project = await db.get(Project, build.project_id)
    if project is None:
        raise NotFound("build project no longer exists")
    if build.status in {
        BuildStatus.COMPLETED.value,
        BuildStatus.CANCELLED.value,
    }:
        raise Conflict(f"build is already {build.status}")
    if build.status == BuildStatus.FAILED.value and resume_from_stage is None:
        raise Conflict(f"build is already {build.status}; use retry to resume from a stage")
    version = await get_version(db, build.blueprint_version_id)
    blueprint = load_document(version)

    if build.workspace_id:
        workspace = await db.get(Workspace, build.workspace_id)
    else:
        workspace = None
    if workspace is None:
        workspace = await create_workspace(db, project, build_id=build.id)
        build.workspace_id = workspace.id
        await db.flush()

    settings = get_settings()
    if llm is None:
        from reforge_api.providers.llm.byok import resolve_llm_for_project

        llm = (await resolve_llm_for_project(db, project, settings=settings)).provider
    ctx = BuildContext(
        db=db,
        build=build,
        project=project,
        version=version,
        blueprint=blueprint,
        workspace=workspace,
        root=resolve_workspace(workspace),
        settings=settings,
        llm=llm,
        provider=provider or get_repository_provider(),
        sandbox=sandbox or get_sandbox(),
        integration_plans={
            module.id: module.integration.model_dump(mode="json")
            for module in blueprint.modules
            if module.integration is not None
        },
    )
    bind_context(project_id=project.id, build_id=build.id)

    start_stage: BuildStage | None = None
    if resume_from_stage is not None:
        start_stage = (
            resume_from_stage
            if isinstance(resume_from_stage, BuildStage)
            else BuildStage(resume_from_stage)
        )
    elif build.status == BuildStatus.PAUSED.value:
        start_stage = _first_incomplete_stage(build)

    if build.status == BuildStatus.PENDING.value:
        assert_build_transition(build.status, BuildStatus.RUNNING)
        build.status = BuildStatus.RUNNING.value
        build.started_at = build.started_at or utcnow()
        if not (build.metrics or {}).get("stage_plan") and not (build.stages or {}):
            build.metrics = {
                **(build.metrics or {}),
                "pipeline_version": BUILD_PIPELINE_VERSION,
                "stage_plan": [stage.value for stage in STAGE_ORDER],
            }
    elif build.status in {BuildStatus.PAUSED.value, BuildStatus.FAILED.value}:
        assert_build_transition(build.status, BuildStatus.RUNNING)
        build.status = BuildStatus.RUNNING.value
        build.completed_at = None
        build.failure_summary = None
        build.pause_requested = False
        build.cancel_requested = False
        build.repair_attempts = 0
        if project.status in {ProjectStatus.FAILED.value, ProjectStatus.APPROVED.value}:
            await transition_project(db, project, ProjectStatus.BUILDING, reason="build resumed/retried")
        if start_stage is not None:
            start_idx = STAGE_ORDER.index(start_stage)
            stages_copy = dict(build.stages or {})
            for later in STAGE_ORDER[start_idx:]:
                stages_copy.pop(later.value, None)
            build.stages = stages_copy
            build.current_stage = start_stage.value
        await publish(
            db,
            project_id=project.id,
            event_type=EventType.BUILD_RESUMED,
            payload={
                "build_id": build.id,
                "stage": start_stage.value if start_stage else build.current_stage,
            },
            build_id=build.id,
        )
    await db.flush()
    await db.commit()

    handlers = _stage_handlers()
    stages_to_run = STAGE_ORDER
    if start_stage is not None:
        start_idx = STAGE_ORDER.index(start_stage)
        if start_idx > 0:
            await _rehydrate_context(ctx)
        stages_to_run = STAGE_ORDER[start_idx:]

    try:
        with build_mode():
            for stage in stages_to_run:
                await _execute_stage(ctx, stage, handlers[stage])
        await _finalize(ctx)
    except BuildCancelled:
        build.status = BuildStatus.CANCELLED.value
        build.cancel_requested = False
        build.pause_requested = False
        build.completed_at = utcnow()
        build.failure_summary = "cancelled by operator"
        await db.flush()
        if project.status in {ProjectStatus.BUILDING.value, ProjectStatus.TESTING.value}:
            await transition_project(db, project, ProjectStatus.CANCELLED, reason="build cancelled")
        await publish(
            db,
            project_id=project.id,
            event_type=EventType.BUILD_CANCELLED,
            payload={"build_id": build.id},
            build_id=build.id,
        )
        await db.commit()
    except BuildPaused as exc:
        build.status = BuildStatus.PAUSED.value
        build.pause_requested = False
        build.failure_summary = f"paused: {exc}"[:1000] if str(exc) else None
        await db.flush()
        await publish(
            db,
            project_id=project.id,
            event_type=EventType.BUILD_PAUSED,
            payload={"build_id": build.id, "reason": str(exc)[:300]},
            build_id=build.id,
        )
        await db.commit()
    except Exception as exc:
        build.status = BuildStatus.FAILED.value
        build.pause_requested = False
        build.cancel_requested = False
        build.completed_at = utcnow()
        build.failure_summary = str(exc)[:2000]
        await db.flush()
        if project.status in {ProjectStatus.BUILDING.value, ProjectStatus.TESTING.value}:
            await transition_project(db, project, ProjectStatus.FAILED, reason="build failed")
        await publish(
            db,
            project_id=project.id,
            event_type=EventType.BUILD_FAILED,
            payload={"build_id": build.id, "stage": build.current_stage, "error": str(exc)[:500]},
            build_id=build.id,
        )
        await db.commit()
        log.error("build_failed", build_id=build.id, stage=build.current_stage, error=str(exc))
    return build


async def _finalize(ctx: BuildContext) -> None:
    build = ctx.build
    assert_build_transition(build.status, BuildStatus.COMPLETED)
    build.status = BuildStatus.COMPLETED.value
    build.completed_at = utcnow()
    build.pause_requested = False
    build.cancel_requested = False
    if ctx.project.status == ProjectStatus.BUILDING.value:
        await transition_project(ctx.db, ctx.project, ProjectStatus.TESTING, reason="validation complete")
    if ctx.project.status == ProjectStatus.TESTING.value:
        await transition_project(ctx.db, ctx.project, ProjectStatus.COMPLETED, reason="build complete")
    await publish(
        ctx.db,
        project_id=ctx.project.id,
        event_type=EventType.BUILD_COMPLETED,
        payload={
            "build_id": build.id,
            "stages": len(build.stages or {}),
            "deferred_modules": ctx.deferred,
            "manifest_id": build.build_manifest_id,
            "metrics": build.metrics or {},
        },
        build_id=build.id,
    )
    await ctx.db.flush()
    await ctx.db.commit()


# --------------------------------------------------------------------------- stages


def _stage_handlers() -> dict[BuildStage, Callable[[BuildContext], Awaitable[None]]]:
    return {
        BuildStage.BLUEPRINT_VALIDATION: _stage_blueprint_validation,
        BuildStage.CANDIDATE_DISCOVERY: _stage_candidate_discovery,
        BuildStage.REPOSITORY_ACQUISITION: _stage_repository_acquisition,
        BuildStage.REPOSITORY_ANALYSIS: _stage_repository_analysis,
        BuildStage.CANDIDATE_SELECTION: _stage_candidate_selection,
        BuildStage.EXTRACTION_PLANNING: _stage_extraction_planning,
        BuildStage.SOURCE_EXTRACTION: _stage_source_extraction,
        BuildStage.CONTRACT_GENERATION: _stage_contract_generation,
        BuildStage.COMPATIBILITY_ADAPTATION: _stage_compatibility_adaptation,
        BuildStage.DEPENDENCY_RESOLUTION: _stage_dependency_resolution,
        BuildStage.MODULE_INTEGRATION: _stage_module_integration,
        BuildStage.UNIT_VALIDATION: _stage_unit_validation,
        BuildStage.INTEGRATION_VALIDATION: _stage_integration_validation,
        BuildStage.SECURITY_VALIDATION: _stage_security_validation,
        BuildStage.END_TO_END_VALIDATION: _stage_end_to_end_validation,
        BuildStage.PRODUCT_VERIFICATION: _stage_product_verification,
        BuildStage.CODEBASE_CLEANUP: _stage_codebase_cleanup,
        BuildStage.ARTIFACT_PACKAGING: _stage_artifact_packaging,
    }


async def _stage_blueprint_validation(ctx: BuildContext) -> None:
    blueprint = validate_blueprint(ctx.version.document)
    order = topological_order(blueprint)
    ctx.integration_plans = {
        module.id: module.integration.model_dump(mode="json")
        for module in blueprint.modules
        if module.integration is not None
    }
    ctx.stage_detail.update(
        {
            "modules": blueprint.module_ids(),
            "requirements": len(getattr(blueprint, "requirements", []) or []),
            "integration_order": order,
            "composition_strategies": {
                module.id: str(module.composition_strategy) for module in blueprint.modules
            },
        }
    )
    artifact = await put_artifact(
        ctx.db,
        project_id=ctx.project.id,
        kind="blueprint-validation",
        data={
            "order": order,
            "modules": blueprint.module_ids(),
            "schema_version": blueprint.schema_version,
            "target_license": blueprint.target_license,
            "target_chassis": blueprint.target_chassis.model_dump(mode="json"),
            "composition_strategies": {
                module.id: str(module.composition_strategy) for module in blueprint.modules
            },
            "integration_plans": ctx.integration_plans,
        },
        build_id=ctx.build.id,
    )
    ctx.artifacts["blueprint-validation"] = artifact.id


async def _stage_candidate_discovery(ctx: BuildContext) -> None:
    agent = DiscoveryAgent(ctx.provider, ctx.settings)
    user_repositories = normalize_repository_urls(
        (ctx.blueprint.metadata or {}).get("user_repositories") or []
    )
    ran_any = False
    for module in ctx.blueprint.modules:
        rows = (
            await ctx.db.execute(
                select(CandidateEvaluation)
                .where(
                    CandidateEvaluation.blueprint_version_id == ctx.version.id,
                    CandidateEvaluation.module_id == module.id,
                )
                .order_by(CandidateEvaluation.rank)
            )
        ).scalars().all()
        if rows:
            continue
        ran_any = True
        budget = DiscoveryBudget(
            max_queries_per_module=ctx.settings.discovery_max_queries_per_module,
            max_candidates_per_module=ctx.settings.discovery_max_candidates_per_module,
            max_candidates_retained=ctx.settings.discovery_max_candidates_retained,
            max_api_inspections_per_module=ctx.settings.discovery_max_api_inspections_per_module,
            max_targeted_inspections_per_module=ctx.settings.discovery_max_targeted_inspections_per_module,
            max_clones_per_module=ctx.settings.discovery_max_clones_per_module,
            language=_discovery_language(ctx.blueprint.architecture.stack, ctx.project.target_chassis),
        )
        await agent.discover_module(
            ctx.db,
            project=ctx.project,
            blueprint_version_id=ctx.version.id,
            module=module.model_dump(mode="json"),
            budget=budget,
            user_repositories=user_repositories,
        )
        await publish(
            ctx.db,
            project_id=ctx.project.id,
            event_type=EventType.REPOSITORY_SEARCH_STARTED,
            payload={"module_id": module.id, "queries": budget.used_queries},
            build_id=ctx.build.id,
        )
        searched = list(ctx.stage_detail.setdefault("searched", []))
        searched.append({"module_id": module.id, "queries": budget.used_queries})
        ctx.stage_detail["searched"] = searched
    if ran_any and user_repositories:
        await consolidate_user_repository_evaluations(ctx.db, ctx.version.id)
    ctx.stage_detail["modules_searched"] = [module.id for module in ctx.blueprint.modules]
    ctx.stage_detail["user_repositories"] = [str(item) for item in user_repositories]


async def _stage_repository_acquisition(ctx: BuildContext) -> None:
    for module in ctx.blueprint.modules:
        evaluation = (
            await ctx.db.execute(
                select(CandidateEvaluation)
                .where(
                    CandidateEvaluation.blueprint_version_id == ctx.version.id,
                    CandidateEvaluation.module_id == module.id,
                    CandidateEvaluation.decision != CandidateDecision.REJECTED.value,
                )
                .order_by(CandidateEvaluation.rank)
            )
        ).scalars().first()
        if evaluation is None:
            ctx.deferred.append(module.id)
            continue
        repository = await ctx.db.get(Repository, evaluation.repository_id)
        if repository is None:
            ctx.deferred.append(module.id)
            continue
        approved_plan = ctx.integration_plans.get(module.id) or {}
        approved_mode = str(approved_plan.get("mode") or "")
        if approved_mode in {"package", "sdk", "hosted_api", "service"}:
            # Package/API/service reuse needs no source snapshot; cloning here
            # would only tempt the build into reimplementing the surface.
            ctx.selections[module.id] = ModuleSelection(
                module_id=module.id,
                repository=repository,
                evaluation=evaluation,
                snapshot=None,
            )
            continue
        funnel_evidence = evaluation.evidence or {}
        if "clone_approved" in funnel_evidence and not funnel_evidence.get("clone_approved"):
            # Tier 4 is the only gate that permits a clone; candidates that did
            # not reach it stay metadata-only and the module is deferred.
            ctx.deferred.append(module.id)
            continue
        snapshot = await acquire_snapshot(
            ctx.db, project=ctx.project, repository=repository, provider=ctx.provider
        )
        evaluation.snapshot_id = snapshot.id
        ctx.selections[module.id] = ModuleSelection(
            module_id=module.id, repository=repository, evaluation=evaluation, snapshot=snapshot
        )
        cloned = list(ctx.stage_detail.setdefault("cloned", []))
        cloned.append({"module_id": module.id, "repository": repository.canonical_url})
        ctx.stage_detail["cloned"] = cloned
    await ctx.db.flush()
    ctx.stage_detail["cloned_count"] = len(ctx.stage_detail.get("cloned") or [])
    ctx.stage_detail["reuse_mode_count"] = sum(
        1
        for module in ctx.blueprint.modules
        if (ctx.integration_plans.get(module.id) or {}).get("mode")
        in {"package", "sdk", "hosted_api", "service"}
    )
    ctx.stage_detail["deferred"] = sorted(set(ctx.deferred))


async def _stage_repository_analysis(ctx: BuildContext) -> None:
    analyzed: list[dict[str, Any]] = []
    for selection in list(ctx.selections.values()):
        if selection.snapshot is None:
            continue
        existing = await latest_analysis(ctx.db, selection.snapshot.id)
        selection.analysis = existing or await analyze_snapshot(
            ctx.db,
            project=ctx.project,
            repository=selection.repository,
            snapshot=selection.snapshot,
            llm=ctx.llm,
        )
        analyzed.append(
            {
                "module_id": selection.module_id,
                "repository": f"{selection.repository.owner}/{selection.repository.name}",
                "cached": existing is not None,
            }
        )
        ctx.stage_detail["analyzed"] = analyzed
    ctx.stage_detail["analyzed_count"] = len(analyzed)


async def _stage_candidate_selection(ctx: BuildContext) -> None:
    summary: dict[str, Any] = {}
    modules_by_id = {module.id: module for module in ctx.blueprint.modules}
    for module_id, selection in ctx.selections.items():
        module = modules_by_id.get(module_id)
        module_label = module.name if module is not None else module_id
        winner_name = f"{selection.repository.owner}/{selection.repository.name}"
        winner_score = float((selection.evaluation.scores or {}).get("total") or 0.0)
        rows = (
            await ctx.db.execute(
                select(CandidateEvaluation)
                .where(
                    CandidateEvaluation.blueprint_version_id == ctx.version.id,
                    CandidateEvaluation.module_id == module_id,
                )
                .order_by(CandidateEvaluation.rank)
            )
        ).scalars().all()
        for row in rows:
            evidence = dict(row.evidence or {})
            if row.id == selection.evaluation.id:
                row.decision = CandidateDecision.SELECTED.value
                why = str(evidence.get("why_selected") or "").strip()
                if why:
                    row.decision_reason = f"Selected for {module_label}: {why}"
                else:
                    row.decision_reason = (
                        f"Selected for {module_label}: highest weighted fit ({winner_score:.2f}) "
                        f"from {winner_name}."
                    )
                evidence["why_selected"] = row.decision_reason
                row.evidence = evidence
            elif row.decision == CandidateDecision.REJECTED.value and (row.decision_reason or "").strip():
                # Preserve specific discovery rejection reasons (language, chassis conflict, user link error, etc.)
                if not evidence.get("rejection_reason"):
                    evidence["rejection_reason"] = row.decision_reason
                    row.evidence = evidence
            else:
                row.decision = CandidateDecision.REJECTED.value
                row_score = float((row.scores or {}).get("total") or 0.0)
                reason = (
                    f"Not selected for {module_label}: lower overall fit ({row_score:.2f}) "
                    f"than {winner_name} ({winner_score:.2f})."
                )
                row.decision_reason = reason
                evidence["rejection_reason"] = reason
                row.evidence = evidence
        summary[module_id] = selection_output(list(rows))
        selected = list(ctx.stage_detail.setdefault("selected", []))
        selected.append(
            {
                "module_id": module_id,
                "module": module_label,
                "repository": selection.repository.canonical_url,
                "score": round(winner_score, 3),
            }
        )
        ctx.stage_detail["selected"] = selected
        await publish(
            ctx.db,
            project_id=ctx.project.id,
            event_type=EventType.CANDIDATE_SELECTED,
            payload={
                "module_id": module_id,
                "repository": selection.repository.canonical_url,
                "snapshot_id": selection.snapshot.id if selection.snapshot else None,
            },
            build_id=ctx.build.id,
        )
    artifact = await put_artifact(
        ctx.db,
        project_id=ctx.project.id,
        kind="candidate-selection",
        data=summary,
        build_id=ctx.build.id,
    )
    ctx.artifacts["candidate-selection"] = artifact.id


async def _stage_extraction_planning(ctx: BuildContext) -> None:
    plans: dict[str, Any] = {}
    modules = {module.id: module for module in ctx.blueprint.modules}
    for module_id, selection in ctx.selections.items():
        module = modules.get(module_id)
        if module is None:
            continue
        if (ctx.integration_plans.get(module_id) or {}).get("mode") in {
            "package",
            "sdk",
            "hosted_api",
            "service",
        }:
            # Approved package/API/service integrations have no source snapshot;
            # their glue is generated from the persisted contract instead.
            continue
        if selection.snapshot is None or selection.analysis is None:
            ctx.deferred.append(module_id)
            continue
        files = await read_snapshot_files(selection.snapshot)
        texts = {
            path: data.decode("utf-8", errors="replace")
            for path, data in files.items()
            if len(data) < 400_000
        }
        ctx.texts[module_id] = texts
        entry_points = list(selection.analysis.entry_points or [])
        semantic = None
        if entry_points and str(module.composition_strategy) == "extract":
            semantic = await asyncio.to_thread(
                analyze_typescript_texts, texts, entry_points
            )
        if semantic is not None:
            ctx.ts_closures[module_id] = {
                "engine": semantic.engine,
                "version": semantic.version,
                "files": semantic.files,
                "external_packages": semantic.external_packages,
                "declarations": semantic.declarations,
                "unresolved": semantic.unresolved,
                "error": semantic.error,
            }
        license_spdx = selection.analysis.license_findings.get("spdx")
        plan = plan_extraction(
            module_id=module_id,
            texts=texts,
            entry_points=entry_points,
            license_spdx=str(license_spdx) if license_spdx else None,
            max_files=ctx.settings.discovery_max_files_per_candidate,
            target_license=ctx.blueprint.target_license,
            composition_strategy=str(module.composition_strategy),
            semantic=semantic,
            chassis=ctx.blueprint.target_chassis,
        )
        if semantic is not None and semantic.error:
            plan.notes.append(f"compiler analysis unavailable: {semantic.error[:200]}")
        for finding in scan_untrusted_files(
            {
                path: text
                for path, text in texts.items()
                if path.lower().endswith((".md", ".txt", ".ts", ".tsx", ".js", ".jsx"))
            }
        ):
            ctx.injection_findings.append(finding.as_dict())
        ctx.plans[module_id] = plan
        plans[module_id] = plan.as_dict()
        planned = list(ctx.stage_detail.setdefault("planned", []))
        planned.append(
            {
                "module_id": module_id,
                "files": len(plan.files),
                "strategy": str(module.composition_strategy),
            }
        )
        ctx.stage_detail["planned"] = planned
    artifact = await put_artifact(
        ctx.db,
        project_id=ctx.project.id,
        kind="extraction-plan",
        data={
            "modules": plans,
            "target_license": ctx.blueprint.target_license,
            "target_chassis": ctx.blueprint.target_chassis.model_dump(mode="json"),
            "compiler": {
                module_id: closure
                for module_id, closure in ctx.ts_closures.items()
            },
            "injection_findings": ctx.injection_findings,
        },
        build_id=ctx.build.id,
    )
    ctx.artifacts["extraction-plan"] = artifact.id
    await publish(
        ctx.db,
        project_id=ctx.project.id,
        event_type=EventType.EXTRACTION_PLANNED,
        payload={
            "modules": sorted(ctx.plans),
            "compiler": {k: v.get("engine") for k, v in ctx.ts_closures.items()},
        },
        build_id=ctx.build.id,
    )


async def _ensure_approval(ctx: BuildContext, *, approval_type: ApprovedStage, payload: dict[str, Any]) -> str:
    pending = (
        await ctx.db.execute(
            select(Approval).where(
                Approval.project_id == ctx.project.id,
                Approval.approval_type == approval_type.value,
                Approval.status == "pending",
            )
        )
    ).scalars().first()
    if pending is not None:
        return pending.id
    approval = await request_approval(
        ctx.db,
        ctx.project,
        approval_type=approval_type,
        payload=payload,
        blueprint_version_id=ctx.version.id,
        build_id=ctx.build.id,
    )
    return approval.id


async def _record_reuse_integration(
    ctx: BuildContext,
    module: Any,
    selection: ModuleSelection,
    composed: CompositionResult,
) -> None:
    module_id = module.id
    mode = str(composed.mode or "package")
    destination_paths = list(composed.files)
    component = (
        await ctx.db.execute(
            select(IntegrationComponent).where(
                IntegrationComponent.build_id == ctx.build.id,
                IntegrationComponent.module_id == module_id,
            )
        )
    ).scalars().first()
    if component is None:
        component = IntegrationComponent(
            id=f"icp_{module_id}_{ctx.build.id[-8:]}",
            build_id=ctx.build.id,
            module_id=module_id,
        )
        ctx.db.add(component)
    component.snapshot_id = None
    component.source_paths = []
    component.destination_paths = destination_paths
    component.transformation_records = [
        record.model_dump(mode="json") for record in composed.transformations
    ]
    component.integration_status = IntegrationStatus.INTEGRATED.value
    if mode in {"package", "sdk"}:
        dependency = composed.dependency or {}
        usage_summary = (
            f"Installed {dependency.get('name', 'upstream package')}@"
            f"{dependency.get('version', 'latest')} and generated only the adapter for "
            f"{module.name}."
        )
    else:
        env_names = ", ".join(str(item.get("name")) for item in composed.env_vars)
        usage_summary = (
            f"Integrated the upstream {mode.replace('_', ' ')} through a typed HTTP client "
            f"({env_names or 'configured base URL'}) for {module.name}; no upstream code was copied."
        )
    selection.evaluation.evidence = {
        **(selection.evaluation.evidence or {}),
        "composition_strategy": str(module.composition_strategy),
        "integration_mode": mode,
        "used_files": destination_paths,
        "destination_paths": destination_paths,
        "commit_sha": None,
        "usage_summary": usage_summary,
    }
    artifact = await put_artifact(
        ctx.db,
        project_id=ctx.project.id,
        kind=f"composition-{module_id}",
        data=composed.as_dict(),
        build_id=ctx.build.id,
    )
    ctx.artifacts[f"composition-{module_id}"] = artifact.id
    await publish(
        ctx.db,
        project_id=ctx.project.id,
        event_type=EventType.SOURCE_EXTRACTED,
        payload={
            "module_id": module_id,
            "strategy": str(module.composition_strategy),
            "mode": mode,
            "files": len(destination_paths),
            "artifact_id": artifact.id,
        },
        build_id=ctx.build.id,
    )


async def _stage_source_extraction(ctx: BuildContext) -> None:
    if not ctx.plans and ctx.selections:
        await _stage_extraction_planning(ctx)
    reuse_ids = {
        module.id
        for module in ctx.blueprint.modules
        if (ctx.integration_plans.get(module.id) or {}).get("mode")
        in {"package", "sdk", "hosted_api", "service"}
    }
    license_granted = await has_granted_approval(
        ctx.db, ctx.project.id, ApprovedStage.LICENSE_EXCEPTION
    )
    architecture_granted = await has_granted_approval(
        ctx.db, ctx.project.id, ApprovedStage.REPLACE_IMPLEMENTATION
    )
    modules = {module.id: module for module in ctx.blueprint.modules}
    blocked: list[dict[str, Any]] = []
    for module_id, plan in ctx.plans.items():
        if module_id in reuse_ids:
            continue
        selection = ctx.selections.get(module_id)
        module = modules.get(module_id)
        if selection is None or module is None:
            continue
        strategy = str(module.composition_strategy)
        license_requires = bool(plan.requires_approval) and not bool(
            (plan.license_policy or {}).get("allowed", True)
        )
        chassis_requires = bool(plan.chassis_conflicts)
        missing_license = license_requires and not license_granted
        missing_architecture = chassis_requires and not architecture_granted
        if plan.requires_approval and (missing_license or missing_architecture):
            approval_type = (
                ApprovedStage.LICENSE_EXCEPTION
                if missing_license
                else ApprovedStage.REPLACE_IMPLEMENTATION
            )
            approval_id = await _ensure_approval(
                ctx,
                approval_type=approval_type,
                payload={
                    "module_id": module_id,
                    "license": plan.license_spdx,
                    "license_policy": plan.license_policy,
                    "chassis_conflicts": plan.chassis_conflicts,
                    "reason": "license or chassis policy requires an explicit decision",
                },
            )
            blocked.append({"module_id": module_id, "approval_id": approval_id})
            continue

        if strategy == "extract":
            try:
                result = extract_module(
                    plan=plan,
                    texts=ctx.texts.get(module_id, {}),
                    destination_root=ctx.root,
                    repository=selection.repository.canonical_url,
                    commit_sha=selection.snapshot.commit_sha if selection.snapshot else "",
                    license_spdx=plan.license_spdx,
                    force=license_granted or architecture_granted,
                )
            except LicensePolicyViolation as exc:
                approval_id = await _ensure_approval(
                    ctx,
                    approval_type=ApprovedStage.LICENSE_EXCEPTION,
                    payload={**exc.details, "module_id": module_id},
                )
                blocked.append({"module_id": module_id, "approval_id": approval_id})
                continue
            ctx.extractions[module_id] = result
            if not result.files:
                ctx.deferred.append(module_id)
            source_paths = [record.original_path for record in result.file_provenance]
            destination_paths = [record.destination_path for record in result.file_provenance]
            transformations = [
                record.model_dump(mode="json") for record in result.transformations
            ]
            artifact_data = result.as_dict()
            artifact_kind = f"extraction-{module_id}"
            artifact_key = f"extraction-{module_id}"
        else:
            try:
                composed = compose_module(
                    module=module,
                    destination_root=ctx.root,
                    upstream_reference=selection.repository.canonical_url,
                )
            except ReforgeError as exc:
                plan.notes.append(f"composition failed: {exc.message}")
                ctx.deferred.append(module_id)
                continue
            ctx.generated[module_id] = composed
            source_paths = []
            destination_paths = composed.files
            transformations = [
                record.model_dump(mode="json") for record in composed.transformations
            ]
            artifact_data = composed.as_dict()
            artifact_kind = f"composition-{module_id}"
            artifact_key = f"composition-{module_id}"

        extracted = list(ctx.stage_detail.setdefault("modules", []))
        extracted.append(
            {
                "module_id": module_id,
                "strategy": strategy,
                "files": len(destination_paths),
                "sources": source_paths[:5],
            }
        )
        ctx.stage_detail["modules"] = extracted
        ctx.stage_detail["extracted_files"] = sum(item["files"] for item in extracted)

        component = (
            await ctx.db.execute(
                select(IntegrationComponent).where(
                    IntegrationComponent.build_id == ctx.build.id,
                    IntegrationComponent.module_id == module_id,
                )
            )
        ).scalars().first()
        if component is None:
            component = IntegrationComponent(
                id=f"icp_{module_id}_{ctx.build.id[-8:]}",
                build_id=ctx.build.id,
                module_id=module_id,
            )
            ctx.db.add(component)
        component.snapshot_id = selection.snapshot.id if selection.snapshot else None
        component.source_paths = source_paths
        component.destination_paths = destination_paths
        component.transformation_records = transformations
        component.integration_status = IntegrationStatus.EXTRACTED.value

        # Record exact usage details on the selected candidate evaluation so the Discover tab
        # shows what was actually used from this repository and why.
        if strategy == "extract":
            preview_paths = ", ".join(source_paths[:4])
            more = f" (+{len(source_paths) - 4} more)" if len(source_paths) > 4 else ""
            usage_summary = (
                f"Extracted {len(source_paths)} source file(s) ({preview_paths}{more}) for {module.name}."
                if source_paths
                else f"No extractable source files found for {module.name}; module deferred to generated scaffold."
            )
        elif strategy == "package":
            pkgs = [str(p) for p in (module.package_dependencies or [])]
            usage_summary = (
                f"Installed package dependency ({', '.join(pkgs)}) with canonical adapter for {module.name}."
                if pkgs
                else f"Wired managed package adapter for {module.name}."
            )
        elif strategy == "adapt_pattern":
            usage_summary = (
                f"Adapted architectural pattern from {selection.repository.owner}/{selection.repository.name} "
                f"into {len(destination_paths)} native file(s) for {module.name}."
            )
        else:
            usage_summary = f"Generated {len(destination_paths)} native file(s) for {module.name}."
        selection.evaluation.evidence = {
            **(selection.evaluation.evidence or {}),
            "composition_strategy": strategy,
            "used_files": source_paths if source_paths else destination_paths,
            "destination_paths": destination_paths,
            "commit_sha": selection.snapshot.commit_sha if selection.snapshot else None,
            "usage_summary": usage_summary,
        }
        artifact = await put_artifact(
            ctx.db,
            project_id=ctx.project.id,
            kind=artifact_kind,
            data=artifact_data,
            build_id=ctx.build.id,
        )
        ctx.artifacts[artifact_key] = artifact.id
        await publish(
            ctx.db,
            project_id=ctx.project.id,
            event_type=EventType.SOURCE_EXTRACTED,
            payload={
                "module_id": module_id,
                "strategy": strategy,
                "files": len(destination_paths),
                "artifact_id": artifact.id,
            },
            build_id=ctx.build.id,
        )
    for module in ctx.blueprint.modules:
        if module.id not in reuse_ids:
            continue
        selection = ctx.selections.get(module.id)
        if selection is None:
            ctx.deferred.append(module.id)
            continue
        approved_plan = ctx.integration_plans.get(module.id) or {}
        try:
            composed = compose_integration(
                module=module,
                destination_root=ctx.root,
                plan=approved_plan,
                upstream_reference=selection.repository.canonical_url,
            )
        except ReforgeError as exc:
            ctx.deferred.append(module.id)
            log.warning(
                "reuse_integration_failed",
                build_id=ctx.build.id,
                module_id=module.id,
                error=exc.message,
            )
            continue
        ctx.generated[module.id] = composed
        await _record_reuse_integration(ctx, module, selection, composed)
    await ctx.db.flush()
    if blocked:
        raise ApprovalBlocked(
            blocked[0]["approval_id"],
            "license approval required (or an architecture exception) for modules: "
            f"{', '.join(item['module_id'] for item in blocked)}",
        )


async def _stage_contract_generation(ctx: BuildContext) -> None:
    written = write_contracts(ctx.root, ctx.blueprint)
    artifact = await put_artifact(
        ctx.db,
        project_id=ctx.project.id,
        kind="contracts",
        data={"files": written, "modules": ctx.blueprint.module_ids()},
        build_id=ctx.build.id,
    )
    ctx.artifacts["contracts"] = artifact.id
    ctx.stage_detail["files"] = written


async def _stage_compatibility_adaptation(ctx: BuildContext) -> None:  # noqa: C901
    analyses = [
        (module_id, selection.analysis)
        for module_id, selection in ctx.selections.items()
        if selection.analysis is not None
    ]
    edges = edges_from_analyses(analyses)
    conflicts = detect_conflicts(edges)
    ctx.conflicts = [conflict.as_dict() for conflict in conflicts]
    written = write_adapters(ctx.root, ctx.blueprint)
    ctx.stage_detail["conflicts"] = len(ctx.conflicts)
    ctx.stage_detail["adapters"] = written
    needs_approval = [conflict for conflict in conflicts if conflict.requires_approval]
    approval_id = None
    if needs_approval:
        approval_id = await _ensure_approval(
            ctx,
            approval_type=ApprovedStage.REPLACE_IMPLEMENTATION,
            payload={
                "reason": "dependency conflicts require an architecture decision",
                "conflicts": ctx.conflicts,
            },
        )
    artifact = await put_artifact(
        ctx.db,
        project_id=ctx.project.id,
        kind="dependency-conflicts",
        data={"edges": [edge.as_dict() for edge in edges], "conflicts": ctx.conflicts},
        build_id=ctx.build.id,
    )
    ctx.artifacts["dependency-conflicts"] = artifact.id
    ctx.artifacts["adapters"] = (
        await put_artifact(
            ctx.db,
            project_id=ctx.project.id,
            kind="adapters",
            data={"files": written},
            build_id=ctx.build.id,
        )
    ).id
    if approval_id:
        log.info(
            "dependency_conflicts_await_approval",
            build_id=ctx.build.id,
            approval_id=approval_id,
        )


async def _stage_dependency_resolution(ctx: BuildContext) -> None:
    analyses = [
        (module_id, selection.analysis)
        for module_id, selection in ctx.selections.items()
        if selection.analysis is not None
    ]
    edges = edges_from_analyses(analyses)
    conflicts = detect_conflicts(edges)
    ctx.dependencies = merged_dependencies(edges, conflicts)
    # Package-strategy modules declare their runtime dependencies explicitly;
    # they are installed by phase 1 and never pulled through extraction.
    for module in ctx.blueprint.modules:
        if str(module.composition_strategy) == "package":
            for dependency in module.package_dependencies:
                ctx.dependencies.setdefault(str(dependency), "latest")
        plan = ctx.integration_plans.get(module.id) or {}
        dependency = str(plan.get("dependency_name") or "").strip()
        if dependency:
            # The approved integration contract names the exact upstream
            # dependency that must be installed, even when it differs from the
            # coarse package_dependencies list.
            ctx.dependencies[dependency] = str(
                plan.get("dependency_version") or "latest"
            )
    modules = sorted(ctx.extractions) + sorted(ctx.generated) + sorted(set(ctx.deferred))
    written = write_app_scaffold(
        ctx.root,
        ctx.blueprint,
        modules=modules,
        dependencies=ctx.dependencies,
        conflicts=ctx.conflicts,
    )
    ctx.stage_detail["dependencies"] = dict(sorted(ctx.dependencies.items()))
    ctx.stage_detail["scaffold_files"] = len(written)
    ctx.stage_detail["modules_in_app"] = modules
    ui_files = await write_runnable_app(
        ctx.root,
        project_name=ctx.project.name or ctx.blueprint.project.name,
        description=str(
            (ctx.blueprint.metadata or {}).get("idea")
            or ctx.blueprint.project.description
            or ctx.project.description
        ),
        blueprint_doc=ctx.blueprint.model_dump(mode="json"),
        llm=ctx.llm,
        timeout_seconds=_llm_generation_timeouts(ctx)[0],
    )
    ctx.stage_detail["ui_generated"] = ui_files
    written.extend(ui_files)
    artifact = await put_artifact(
        ctx.db,
        project_id=ctx.project.id,
        kind="dependency-resolution",
        data={"dependencies": ctx.dependencies, "conflicts": ctx.conflicts, "files": written},
        build_id=ctx.build.id,
    )
    ctx.artifacts["dependency-resolution"] = artifact.id


async def _stage_module_integration(ctx: BuildContext) -> None:
    order = integration_order(ctx.blueprint)
    integrated = [
        module_id
        for module_id in order
        if module_id in ctx.extractions or module_id in ctx.generated
    ]
    modules_dir = ctx.root / "src" / "modules"
    modules_dir.mkdir(parents=True, exist_ok=True)
    (modules_dir / "index.ts").write_text(
        "// Modules integrated from approved upstream sources.\n"
        f"export const integratedModules = {json.dumps(integrated)} as const;\n"
        f"export const deferredModules = {json.dumps(sorted(set(ctx.deferred)))} as const;\n",
        encoding="utf-8",
    )
    for component in (
        await ctx.db.execute(
            select(IntegrationComponent).where(IntegrationComponent.build_id == ctx.build.id)
        )
    ).scalars().all():
        component.integration_status = IntegrationStatus.INTEGRATED.value
    ctx.stage_detail["integrated"] = integrated
    ctx.stage_detail["deferred"] = sorted(set(ctx.deferred))
    commit = await workspace_checkpoint(ctx.workspace, "integrate modules")
    for module_id in integrated:
        await publish(
            ctx.db,
            project_id=ctx.project.id,
            event_type=EventType.MODULE_INTEGRATED,
            payload={"module_id": module_id, "commit": commit},
            build_id=ctx.build.id,
        )
    artifact = await put_artifact(
        ctx.db,
        project_id=ctx.project.id,
        kind="integration-checkpoint",
        data={"commit": commit, "integrated": integrated, "deferred": sorted(set(ctx.deferred))},
        build_id=ctx.build.id,
    )
    ctx.artifacts["integration-checkpoint"] = artifact.id


async def _validate_or_repair(ctx: BuildContext, categories: tuple[str, ...]) -> ValidationReport:
    stage_value = ctx.build.current_stage or ctx.build.status
    tracker = _check_progress_tracker(ctx, stage_value)
    report = await run_validation(ctx.sandbox, ctx.root, categories=categories, progress=tracker)
    if report.passed:
        return report
    integrator = IntegratorAgent(ctx.llm)
    canonical_models = [entity.name for entity in ctx.blueprint.canonical_schema.entities]
    while not report.passed and ctx.build.repair_attempts < ctx.settings.build_max_repair_attempts:
        ctx.build.repair_attempts += 1
        failure_text = "\n".join(check.output for check in report.failures)
        task = await start_task(
            ctx.db,
            project_id=ctx.project.id,
            build_id=ctx.build.id,
            agent_type=AgentType.INTEGRATOR,
            task_type="repair",
        )
        task.attempt = ctx.build.repair_attempts
        outcome = await integrator.repair(
            IntegratorInput(
                project_id=ctx.project.id,
                module_id="workspace",
                objective=f"Repair failing validation checks ({', '.join(categories)})",
                composition_strategy="integrate",
                workspace_path=str(ctx.root),
                error_report=failure_text,
                canonical_models=canonical_models,
                attempt=ctx.build.repair_attempts,
            )
        )
        repair_artifact = await put_artifact(
            ctx.db,
            project_id=ctx.project.id,
            kind="repair-attempt",
            data={
                "attempt": ctx.build.repair_attempts,
                "failures": report.as_dict(),
                "patch": outcome.patch,
                "changed_paths": outcome.changed_paths,
                "explanation": outcome.explanation,
            },
            build_id=ctx.build.id,
            created_by_task_id=task.id,
        )
        await finish_task(ctx.db, task, result_artifact_id=repair_artifact.id)
        report = await run_validation(
            ctx.sandbox, ctx.root, categories=categories, progress=tracker
        )
    if not report.passed:
        await put_artifact(
            ctx.db,
            project_id=ctx.project.id,
            kind="validation-failure",
            data=report.as_dict(),
            build_id=ctx.build.id,
        )
        first_failure = report.failures[0] if report.failures else None
        reason = (
            f"validation failed ({first_failure.name}): {first_failure.output.splitlines()[0][:240]}"
            if first_failure and first_failure.output
            else "validation failed"
        )
        raise BuildValidationError(
            reason,
            details={"failures": [check.name for check in report.failures]},
        )
    return report


async def _stage_unit_validation(ctx: BuildContext) -> None:
    ctx.validation = await _validate_or_repair(ctx, ("static", "build"))
    await publish(
        ctx.db,
        project_id=ctx.project.id,
        event_type=EventType.TEST_STARTED,
        payload={"validation": "unit"},
        build_id=ctx.build.id,
    )


async def _stage_integration_validation(ctx: BuildContext) -> None:
    report = await _validate_or_repair(ctx, ("unit", "integration"))
    merged = ValidationReport(checks=[*(ctx.validation.checks if ctx.validation else []), *report.checks])
    ctx.validation = merged
    await publish(
        ctx.db,
        project_id=ctx.project.id,
        event_type=EventType.TEST_PASSED,
        payload={"validation": "integration", "checks": len(report.checks)},
        build_id=ctx.build.id,
    )


async def _stage_security_validation(ctx: BuildContext) -> None:
    tracker = _check_progress_tracker(ctx, BuildStage.SECURITY_VALIDATION.value)
    base = await run_validation(
        ctx.sandbox, ctx.root, categories=("security",), progress=tracker
    )
    secret_check = next((c for c in base.checks if c.name == "secret-scan"), None)
    if secret_check is not None and not secret_check.passed:
        redacted = redact_secrets(ctx.root)
        if redacted:
            ctx.build.repair_attempts += 1
            await workspace_checkpoint(ctx.workspace, "redact hardcoded secret literals")
            redaction_artifact = await put_artifact(
                ctx.db,
                project_id=ctx.project.id,
                kind="security-redaction",
                data={"redacted_files": redacted},
                build_id=ctx.build.id,
            )
            ctx.artifacts["security-redaction"] = redaction_artifact.id
            base = await run_validation(
                ctx.sandbox, ctx.root, categories=("security",), progress=tracker
            )
    files = [record for extraction in ctx.extractions.values() for record in extraction.file_provenance]
    transformations = [
        record for extraction in ctx.extractions.values() for record in extraction.transformations
    ]
    (ctx.root / "THIRD_PARTY_NOTICES.md").write_text(
        render_third_party_notices(
            build_manifest(
                project_id=ctx.project.id,
                build_id=ctx.build.id,
                blueprint_version=ctx.version.version,
                files=files,
                transformations=transformations,
            )
        ),
        encoding="utf-8",
    )
    notices = (ctx.root / "THIRD_PARTY_NOTICES.md").exists()
    licenses = [record.license_spdx for record in files]
    license_granted = await has_granted_approval(
        ctx.db, ctx.project.id, ApprovedStage.LICENSE_EXCEPTION
    )
    denied: list[str] = []
    if not license_granted:
        for plan in ctx.plans.values():
            policy = plan.license_policy or {}
            if policy.get("allowed", True):
                continue
            denied.extend(
                str(conflict.get("license") or "NOASSERTION")
                for conflict in policy.get("conflicts") or []
            )
    architecture_granted = await has_granted_approval(
        ctx.db, ctx.project.id, ApprovedStage.REPLACE_IMPLEMENTATION
    )
    chassis_conflicts = [
        conflict
        for plan in ctx.plans.values()
        for conflict in plan.chassis_conflicts
    ]
    extra = [
        CheckResult(
            name="license-attribution",
            category="security",
            passed=bool(licenses) and notices or not licenses,
            output="" if notices else "THIRD_PARTY_NOTICES.md missing",
        ),
        CheckResult(
            name="license-policy",
            category="security",
            passed=not denied,
            output=", ".join(sorted({entry for entry in denied if entry})),
        ),
        CheckResult(
            name="chassis-boundary",
            category="security",
            passed=not chassis_conflicts or architecture_granted,
            output=", ".join(
                sorted(
                    {
                        str(conflict.get("package") or "unknown")
                        for conflict in chassis_conflicts
                    }
                )
            ),
        ),
        CheckResult(
            name="untrusted-content-scan",
            category="security",
            passed=True,
            output=(
                f"{len(ctx.injection_findings)} prompt-injection signal(s) recorded as data; "
                "repository text never changes policy"
                if ctx.injection_findings
                else ""
            ),
        ),
    ]
    report = ValidationReport(checks=[*base.checks, *extra])
    ctx.validation = ValidationReport(
        checks=[*(ctx.validation.checks if ctx.validation else []), *report.checks]
    )
    if not report.passed:
        failure_summary = "; ".join(
            f"{check.name}: {check.output}" if check.output else check.name
            for check in report.failures
        )
        raise BuildValidationError(
            f"security validation failed ({failure_summary[:300]})",
            details={"failures": [check.as_dict() for check in report.failures]},
        )


async def _stage_end_to_end_validation(ctx: BuildContext) -> None:
    tracker = _check_progress_tracker(ctx, BuildStage.END_TO_END_VALIDATION.value)
    await tracker(
        {"check": "application-start", "category": "end_to_end", "status": "started"}
    )
    result = await run_sandbox_check(
        ctx.sandbox,
        name="application-start",
        category="end_to_end",
        argv=["node", "dist/index.js"],
        workspace=ctx.root,
    )
    await tracker(
        {
            "check": "application-start",
            "category": "end_to_end",
            "status": "passed" if result.passed else "failed",
            "exit_code": result.exit_code,
            "output": (result.output or "").strip()[-2000:],
        }
    )
    ctx.stage_detail["command"] = "node dist/index.js"
    ctx.validation = ValidationReport(
        checks=[*(ctx.validation.checks if ctx.validation else []), result]
    )
    if not result.passed:
        raise BuildValidationError("the assembled application did not start", details={"output": result.output})


async def _stage_product_verification(ctx: BuildContext) -> None:
    """Compare built application & integrated modules against blueprint requirements and auto-fix mismatches."""
    task = await start_task(
        ctx.db,
        project_id=ctx.project.id,
        build_id=ctx.build.id,
        agent_type=AgentType.REVIEWER,
        task_type="product_verification",
    )
    # Only modules whose glue actually landed in the workspace count as
    # integrated; deferred modules (no snapshot, no clone approval, failed
    # composition) must not inflate the alignment score.
    integrated_modules = sorted(set(ctx.extractions) | set(ctx.generated))
    generation_timeout, verdict_timeout = _llm_generation_timeouts(ctx)
    report = await verify_and_align_app(
        ctx.root,
        project_name=ctx.project.name or ctx.blueprint.project.name,
        description=str(
            (ctx.blueprint.metadata or {}).get("idea")
            or ctx.blueprint.project.description
            or ctx.project.description
        ),
        blueprint_doc=ctx.blueprint.model_dump(mode="json"),
        integrated_modules=integrated_modules,
        llm=ctx.llm,
        max_attempts=max(2, ctx.settings.build_max_repair_attempts),
        verdict_timeout=verdict_timeout,
        regen_timeout=generation_timeout,
    )
    ctx.product_verification = report
    ctx.stage_detail.update(
        {
            "alignment_score": report.get("alignment_score"),
            "satisfied": bool(report.get("satisfied")),
            "summary": str(report.get("summary") or ""),
            "auto_repaired": bool(report.get("auto_repaired")),
            "mismatches": report.get("mismatches") or [],
            "missing_features": report.get("missing_features") or [],
            "requirements_checked": report.get("requirements_checked") or [],
            "modules_checked": report.get("modules_checked") or [],
        }
    )
    artifact = await put_artifact(
        ctx.db,
        project_id=ctx.project.id,
        kind="product-verification",
        data=report,
        build_id=ctx.build.id,
        created_by_task_id=task.id,
    )
    await finish_task(ctx.db, task, result_artifact_id=artifact.id)
    ctx.artifacts["product-verification"] = artifact.id

    satisfied = bool(report.get("satisfied", True))
    check = CheckResult(
        name="product-alignment",
        category="end_to_end",
        passed=satisfied,
        output=str(report.get("summary") or "")[:400],
    )
    ctx.validation = ValidationReport(
        checks=[*(ctx.validation.checks if ctx.validation else []), check]
    )
    await publish(
        ctx.db,
        project_id=ctx.project.id,
        event_type=EventType.TEST_PASSED if satisfied else EventType.TEST_FAILED,
        payload={
            "validation": "product_verification",
            "satisfied": satisfied,
            "alignment_score": report.get("alignment_score"),
            "auto_repaired": bool(report.get("auto_repaired")),
            "artifact_id": artifact.id,
        },
        build_id=ctx.build.id,
    )
    # Gate the build: an app that does not match the description after the
    # internal repair loop must not ship as a successful build.
    if not satisfied:
        mismatches = [str(m) for m in (report.get("mismatches") or [])][:5]
        reason = (
            "product verification failed (alignment_score="
            f"{report.get('alignment_score')}): "
            + "; ".join(mismatches)
            if mismatches
            else "product verification failed: app does not satisfy blueprint requirements"
        )
        raise BuildValidationError(
            reason,
            details={
                "alignment_score": report.get("alignment_score"),
                "mismatches": mismatches,
                "missing_features": [str(m) for m in (report.get("missing_features") or [])][:5],
            },
        )


async def _stage_codebase_cleanup(ctx: BuildContext) -> None:
    """Remove unused/excluded files, temp patches, dead references, and empty directories."""
    task = await start_task(
        ctx.db,
        project_id=ctx.project.id,
        build_id=ctx.build.id,
        agent_type=AgentType.INTEGRATOR,
        task_type="codebase_cleanup",
    )
    active_modules = {module.id for module in ctx.blueprint.modules}
    cleanup = cleanup_workspace(ctx.root, active_modules=active_modules)
    ctx.cleanup_report = cleanup.as_dict()

    # Keep provenance / extractions in sync if an incompatible excluded module was removed.
    for mod_id in cleanup.removed_modules:
        ctx.extractions.pop(mod_id, None)
        ctx.generated.pop(mod_id, None)
        if mod_id not in ctx.deferred:
            ctx.deferred.append(mod_id)

    if cleanup.removed_files or cleanup.pruned_references:
        await workspace_checkpoint(ctx.workspace, "cleanup unused files and references")

    ctx.stage_detail.update(
        {
            "removed_files": len(cleanup.removed_files),
            "removed_modules": cleanup.removed_modules,
            "pruned_references": len(cleanup.pruned_references),
        }
    )
    artifact = await put_artifact(
        ctx.db,
        project_id=ctx.project.id,
        kind="codebase-cleanup",
        data=ctx.cleanup_report,
        build_id=ctx.build.id,
        created_by_task_id=task.id,
    )
    await finish_task(ctx.db, task, result_artifact_id=artifact.id)
    ctx.artifacts["codebase-cleanup"] = artifact.id


def _count_lines(text: str) -> int:
    return len(text.splitlines())


def _source_line_total(root: Path) -> int:
    total = 0
    for path in root.rglob("*"):
        if not path.is_file() or set(path.parts) & {".git", "node_modules", "dist"}:
            continue
        if path.suffix not in {".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs"}:
            continue
        try:
            total += _count_lines(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            continue
    return total


def _zip_project(root: Path) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(root.rglob("*")):
            if not path.is_file():
                continue
            relative = path.relative_to(root)
            if ".git" in relative.parts or "node_modules" in relative.parts:
                continue
            archive.write(path, relative.as_posix())
    return buffer.getvalue()


async def _stage_artifact_packaging(ctx: BuildContext) -> None:
    files: list[FileProvenance] = []
    transformations: list[TransformationRecord] = []
    generated = [record for result in ctx.generated.values() for record in result.generated_files]
    for result in ctx.extractions.values():
        files.extend(result.file_provenance)
        transformations.extend(result.transformations)
    for composed_result in ctx.generated.values():
        transformations.extend(composed_result.transformations)

    extracted_lines = sum(
        _count_lines(ctx.texts.get(module_id, {}).get(record.original_path, ""))
        for module_id, result in ctx.extractions.items()
        for record in result.file_provenance
    )
    generated_lines = sum(
        _count_lines((ctx.root / record.path).read_text(encoding="utf-8"))
        for record in generated
        if (ctx.root / record.path).exists()
    )
    total_lines = _source_line_total(ctx.root)
    strategy_counts: dict[str, int] = {}
    for module in ctx.blueprint.modules:
        strategy = str(module.composition_strategy)
        strategy_counts[strategy] = strategy_counts.get(strategy, 0) + 1

    validation = ctx.validation or ValidationReport()
    integrations: list[IntegrationProvenance] = []
    for module in ctx.blueprint.modules:
        plan = ctx.integration_plans.get(module.id) or {}
        mode = str(plan.get("mode") or "")
        if mode not in {"package", "sdk", "hosted_api", "service"}:
            continue
        composed = ctx.generated.get(module.id)
        attribution = composed.attribution if composed else None
        dependency = (attribution or {}).get("dependency") or {}
        integrations.append(
            IntegrationProvenance(
                module_id=module.id,
                repository=str(plan.get("repository_url") or ""),
                mode=mode,
                priority=int(plan.get("priority") or 6),
                license=str(plan.get("license_spdx") or "") or None,
                dependency={
                    str(key): str(value) for key, value in dict(dependency).items()
                },
                base_url=str(plan.get("base_url") or "") or None,
                env_vars=[
                    str(item.get("name"))
                    for item in plan.get("env_vars") or []
                    if item.get("name")
                ],
                service={
                    str(key): str(value)
                    for key, value in dict(plan.get("service") or {}).items()
                },
                glue_files=[
                    record.path for record in composed.generated_files
                ]
                if composed
                else [],
                reason=str(plan.get("reason") or ""),
                notice_text=(
                    f"{module.id} reuses {plan.get('repository_url') or 'an upstream surface'} "
                    f"through its {mode} contract"
                ),
            )
        )
    metrics = composition_metrics(
        extracted_lines=extracted_lines,
        generated_glue_lines=generated_lines,
        total_lines=total_lines,
        build_passed=validation.passed,
        composition_strategies=strategy_counts,
    )
    ctx.stage_detail.update(
        {
            "extracted_lines": extracted_lines,
            "generated_glue_lines": generated_lines,
            "total_lines": total_lines,
            "composition_strategies": strategy_counts,
        }
    )
    manifest = build_manifest(
        project_id=ctx.project.id,
        build_id=ctx.build.id,
        blueprint_version=ctx.version.version,
        target={
            "language": str(ctx.blueprint.architecture.stack.get("language") or "typescript"),
            "runtime": str(ctx.blueprint.architecture.stack.get("runtime") or "node"),
            "license": ctx.blueprint.target_license,
            "chassis": ctx.blueprint.target_chassis.name,
        },
        files=files,
        transformations=transformations,
        generated_files=generated,
        module_composition={
            module.id: str(module.composition_strategy) for module in ctx.blueprint.modules
        },
        composition=metrics,
        validation=ValidationSummary(
            build_passed=validation.by_category("build") or validation.passed,
            unit_tests_passed=validation.by_category("static"),
            integration_tests_passed=validation.by_category("integration"),
            end_to_end_passed=validation.by_category("end_to_end"),
            details={check.name: "passed" if check.passed else "failed" for check in validation.checks},
        ),
        dependency_lock_hashes={},
        configuration_hash=ctx.version.document.get("schema_version", "1.1"),
        integrations=integrations,
    )
    (ctx.root / "BUILD_MANIFEST.json").write_text(
        manifest.model_dump_json(indent=2), encoding="utf-8"
    )
    (ctx.root / "THIRD_PARTY_NOTICES.md").write_text(
        render_third_party_notices(manifest), encoding="utf-8"
    )

    # Independent read-only review (PRD FR-40, Architecture §14.2)
    review_task = await start_task(
        ctx.db,
        project_id=ctx.project.id,
        build_id=ctx.build.id,
        agent_type=AgentType.REVIEWER,
        task_type="independent_review",
    )
    reviewer = ReviewerAgent(ctx.llm)
    review_output = await reviewer.review(
        ReviewerInput(
            project_id=ctx.project.id,
            objective="Independent read-only review of architecture conformance, attribution, and security",
            workspace_path=str(ctx.root),
            build_manifest=manifest.model_dump(mode="json"),
            target_chassis=ctx.blueprint.target_chassis.model_dump(mode="json"),
        )
    )
    review_artifact = await put_artifact(
        ctx.db,
        project_id=ctx.project.id,
        kind="review-report",
        data=review_output.model_dump(mode="json"),
        build_id=ctx.build.id,
        created_by_task_id=review_task.id,
    )
    await finish_task(ctx.db, review_task, result_artifact_id=review_artifact.id)
    ctx.artifacts["review-report"] = review_artifact.id
    ctx.build.metrics = {
        **(ctx.build.metrics or {}),
        **metrics.model_dump(mode="json"),
        "review_verdict": review_output.verdict,
        "review_findings": len(review_output.findings),
        "attribution_complete": review_output.attribution_complete,
        "architecture_conformant": review_output.architecture_conformant,
        "product_alignment_satisfied": bool(ctx.product_verification.get("satisfied", True)),
        "product_alignment_score": float(ctx.product_verification.get("alignment_score", 1.0)),
        "product_auto_repaired": bool(ctx.product_verification.get("auto_repaired", False)),
        "cleanup_removed_files": int(ctx.cleanup_report.get("removed_file_count", 0)),
        "cleanup_pruned_references": int(ctx.cleanup_report.get("pruned_reference_count", 0)),
    }

    manifest_artifact = await put_artifact(
        ctx.db,
        project_id=ctx.project.id,
        kind="build-manifest",
        data=manifest.model_dump(mode="json"),
        build_id=ctx.build.id,
    )
    listing: dict[str, str] = {}
    for path in sorted(ctx.root.rglob("*")):
        if not path.is_file() or set(path.parts) & {".git", "node_modules"}:
            continue
        if path.stat().st_size > 200_000:
            continue
        try:
            listing[path.relative_to(ctx.root).as_posix()] = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
    listing_artifact = await put_artifact(
        ctx.db,
        project_id=ctx.project.id,
        kind="source-listing",
        data={"files": listing},
        build_id=ctx.build.id,
    )
    archive = await put_artifact(
        ctx.db,
        project_id=ctx.project.id,
        kind="application-archive",
        data=_zip_project(ctx.root),
        build_id=ctx.build.id,
        extension="zip",
        metadata={"format": "zip"},
    )
    ctx.build.build_manifest_id = manifest_artifact.id
    ctx.artifacts["build-manifest"] = manifest_artifact.id
    ctx.artifacts["source-listing"] = listing_artifact.id
    ctx.artifacts["application-archive"] = archive.id
    await ctx.db.flush()
