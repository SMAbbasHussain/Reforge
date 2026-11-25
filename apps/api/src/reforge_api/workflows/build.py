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
    TransformationRecord,
    ValidationSummary,
    build_manifest,
    render_third_party_notices,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from reforge_api.agents.discovery import DiscoveryAgent, DiscoveryBudget, selection_output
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
from reforge_api.domain.artifacts import put_artifact
from reforge_api.domain.blueprints import get_version, load_document
from reforge_api.domain.enums import (
    STAGE_ORDER,
    ApprovedStage,
    BuildStage,
    BuildStatus,
    CandidateDecision,
    IntegrationStatus,
    ProjectStatus,
)
from reforge_api.domain.models import (
    Approval,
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
from reforge_api.execution.sandbox import SandboxManager, get_sandbox
from reforge_api.execution.test_runner import (
    CheckResult,
    ValidationReport,
    run_sandbox_check,
    run_validation,
)
from reforge_api.execution.workspaces import create_workspace, resolve_workspace, workspace_checkpoint
from reforge_api.extraction.closure import ExtractionPlan, plan_extraction
from reforge_api.extraction.copy import ExtractionResult, LicensePolicyViolation, extract_module
from reforge_api.intelligence.analysis import analyze_snapshot, latest_analysis
from reforge_api.intelligence.snapshots import acquire_snapshot, read_snapshot_files
from reforge_api.providers import get_llm_provider, get_repository_provider
from reforge_api.providers.github import RepositoryProvider
from reforge_api.providers.llm.base import LLMProvider
from reforge_api.security.policies import build_mode
from reforge_api.settings import Settings, get_settings
from reforge_api.shared.errors import Conflict, NotFound, ReforgeError
from reforge_api.shared.time import utcnow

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
    deferred: list[str] = field(default_factory=list)
    artifacts: dict[str, str] = field(default_factory=dict)
    dependencies: dict[str, str] = field(default_factory=dict)
    conflicts: list[dict[str, Any]] = field(default_factory=list)
    validation: ValidationReport | None = None


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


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
            payload={"stage": stage.value, "attempt": attempts},
            build_id=ctx.build.id,
        )
        await ctx.db.commit()
        started = time.perf_counter()
        try:
            await handler(ctx)
        except (BuildPaused, BuildCancelled):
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
            payload={"stage": stage.value, "attempts": attempts, "duration_ms": duration_ms},
            build_id=ctx.build.id,
        )
        await _set_stage(
            ctx.db, ctx.build, stage, BuildStatus.COMPLETED.value, duration_ms=duration_ms
        )
        await ctx.db.commit()
        metrics.increment("build.stage", stage=stage.value, outcome="completed")
        metrics.observe("build.stage.duration_ms", duration_ms, stage=stage.value)
        log.info("build_stage_completed", stage=stage.value, duration_ms=duration_ms)
        return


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


def schedule_build(build_id: str) -> asyncio.Task[None]:
    """Run a build in the background with its own session."""

    async def _runner() -> None:
        failure: Exception | None = None
        async with session_scope() as session:
            try:
                await run_build(session, build_id)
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
            build.failure_summary = f"build runner crashed: {exc}"[:2000]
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


async def run_build(
    db: AsyncSession,
    build_id: str,
    *,
    sandbox: SandboxManager | None = None,
    llm: LLMProvider | None = None,
    provider: RepositoryProvider | None = None,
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
        BuildStatus.FAILED.value,
    }:
        raise Conflict(f"build is already {build.status}")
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
    ctx = BuildContext(
        db=db,
        build=build,
        project=project,
        version=version,
        blueprint=blueprint,
        workspace=workspace,
        root=resolve_workspace(workspace),
        settings=settings,
        llm=llm or get_llm_provider(),
        provider=provider or get_repository_provider(),
        sandbox=sandbox or get_sandbox(),
    )
    bind_context(project_id=project.id, build_id=build.id)

    if build.status == BuildStatus.PENDING.value:
        assert_build_transition(build.status, BuildStatus.RUNNING)
        build.status = BuildStatus.RUNNING.value
        build.started_at = build.started_at or utcnow()
    elif build.status == BuildStatus.PAUSED.value:
        assert_build_transition(build.status, BuildStatus.RUNNING)
        build.status = BuildStatus.RUNNING.value
        await publish(
            db,
            project_id=project.id,
            event_type=EventType.BUILD_RESUMED,
            payload={"build_id": build.id, "stage": build.current_stage},
            build_id=build.id,
        )
    await db.flush()
    await db.commit()

    handlers = _stage_handlers()
    try:
        with build_mode():
            # Stages are idempotent, so a resumed run replays them safely instead of
            # continuing with a partially reconstructed in-memory context.
            for stage in STAGE_ORDER:
                await _execute_stage(ctx, stage, handlers[stage])
        await _finalize(ctx)
    except BuildCancelled:
        build.status = BuildStatus.CANCELLED.value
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
        BuildStage.ARTIFACT_PACKAGING: _stage_artifact_packaging,
    }


async def _stage_blueprint_validation(ctx: BuildContext) -> None:
    blueprint = validate_blueprint(ctx.version.document)
    order = topological_order(blueprint)
    artifact = await put_artifact(
        ctx.db,
        project_id=ctx.project.id,
        kind="blueprint-validation",
        data={"order": order, "modules": blueprint.module_ids(), "schema_version": blueprint.schema_version},
        build_id=ctx.build.id,
    )
    ctx.artifacts["blueprint-validation"] = artifact.id


async def _stage_candidate_discovery(ctx: BuildContext) -> None:
    agent = DiscoveryAgent(ctx.provider, ctx.settings)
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
        budget = DiscoveryBudget(
            max_queries_per_module=ctx.settings.discovery_max_queries_per_module,
            max_candidates_per_module=ctx.settings.discovery_max_candidates_per_module,
            max_candidates_retained=ctx.settings.discovery_max_candidates_retained,
            language=str(ctx.blueprint.architecture.stack.get("language") or ""),
        )
        await agent.discover_module(
            ctx.db,
            project=ctx.project,
            blueprint_version_id=ctx.version.id,
            module=module.model_dump(mode="json"),
            budget=budget,
        )
        await publish(
            ctx.db,
            project_id=ctx.project.id,
            event_type=EventType.REPOSITORY_SEARCH_STARTED,
            payload={"module_id": module.id, "queries": budget.used_queries},
            build_id=ctx.build.id,
        )


async def _stage_repository_acquisition(ctx: BuildContext) -> None:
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
            ctx.deferred.append(module.id)
            continue
        repository = await ctx.db.get(Repository, evaluation.repository_id)
        if repository is None:
            ctx.deferred.append(module.id)
            continue
        snapshot = await acquire_snapshot(
            ctx.db, project=ctx.project, repository=repository, provider=ctx.provider
        )
        evaluation.snapshot_id = snapshot.id
        ctx.selections[module.id] = ModuleSelection(
            module_id=module.id, repository=repository, evaluation=evaluation, snapshot=snapshot
        )
    await ctx.db.flush()


async def _stage_repository_analysis(ctx: BuildContext) -> None:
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


async def _stage_candidate_selection(ctx: BuildContext) -> None:
    summary: dict[str, Any] = {}
    for module_id, selection in ctx.selections.items():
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
            if row.id == selection.evaluation.id:
                row.decision = CandidateDecision.SELECTED.value
                row.decision_reason = f"Selected for {module_id}: highest weighted fit"
            else:
                row.decision = CandidateDecision.REJECTED.value
                row.decision_reason = f"Not selected for {module_id}: lower weighted fit than {selection.evaluation.id}"
        summary[module_id] = selection_output(list(rows))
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
    for module_id, selection in ctx.selections.items():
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
        license_spdx = selection.analysis.license_findings.get("spdx")
        plan = plan_extraction(
            module_id=module_id,
            texts=texts,
            entry_points=list(selection.analysis.entry_points or []),
            license_spdx=str(license_spdx) if license_spdx else None,
            max_files=ctx.settings.discovery_max_files_per_candidate,
        )
        ctx.plans[module_id] = plan
        plans[module_id] = plan.as_dict()
    artifact = await put_artifact(
        ctx.db,
        project_id=ctx.project.id,
        kind="extraction-plan",
        data=plans,
        build_id=ctx.build.id,
    )
    ctx.artifacts["extraction-plan"] = artifact.id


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


async def _stage_source_extraction(ctx: BuildContext) -> None:
    license_granted = await has_granted_approval(
        ctx.db, ctx.project.id, ApprovedStage.LICENSE_EXCEPTION
    )
    blocked: list[dict[str, Any]] = []
    for module_id, plan in ctx.plans.items():
        selection = ctx.selections.get(module_id)
        if selection is None:
            continue
        try:
            result = extract_module(
                plan=plan,
                texts=ctx.texts.get(module_id, {}),
                destination_root=ctx.root,
                repository=selection.repository.canonical_url,
                commit_sha=selection.snapshot.commit_sha if selection.snapshot else "",
                license_spdx=plan.license_spdx,
                force=license_granted,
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
        component.source_paths = [record.original_path for record in result.file_provenance]
        component.destination_paths = [record.destination_path for record in result.file_provenance]
        component.transformation_records = [
            record.model_dump(mode="json") for record in result.transformations
        ]
        component.integration_status = IntegrationStatus.EXTRACTED.value
        artifact = await put_artifact(
            ctx.db,
            project_id=ctx.project.id,
            kind=f"extraction-{module_id}",
            data=result.as_dict(),
            build_id=ctx.build.id,
        )
        ctx.artifacts[f"extraction-{module_id}"] = artifact.id
        await publish(
            ctx.db,
            project_id=ctx.project.id,
            event_type=EventType.SOURCE_EXTRACTED,
            payload={
                "module_id": module_id,
                "files": len(result.files),
                "artifact_id": artifact.id,
            },
            build_id=ctx.build.id,
        )
    await ctx.db.flush()
    if blocked:
        raise ApprovalBlocked(
            blocked[0]["approval_id"],
            f"license approval required for modules: {', '.join(item['module_id'] for item in blocked)}",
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
    modules = sorted(ctx.extractions) + sorted(set(ctx.deferred))
    written = write_app_scaffold(
        ctx.root,
        ctx.blueprint,
        modules=modules,
        dependencies=ctx.dependencies,
        conflicts=ctx.conflicts,
    )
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
    integrated = [module_id for module_id in order if module_id in ctx.extractions]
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
    report = await run_validation(ctx.sandbox, ctx.root, categories=categories)
    if report.passed:
        return report
    if ctx.build.repair_attempts < ctx.settings.build_max_repair_attempts:
        ctx.build.repair_attempts += 1
        failure_text = "\n".join(check.output[:2000] for check in report.failures)
        try:
            payload = await ctx.llm.complete_json(
                task="repair",
                system="Propose the smallest safe patch that fixes the failing validation checks.",
                user=failure_text,
                schema_hint={"patch": "string", "explanation": "string"},
            )
            patch = str(payload.get("patch") or "")
        except Exception as exc:
            log.warning("repair_proposal_failed", error=str(exc))
            patch = ""
        await put_artifact(
            ctx.db,
            project_id=ctx.project.id,
            kind="repair-attempt",
            data={"attempt": ctx.build.repair_attempts, "failures": report.as_dict(), "patch": patch},
            build_id=ctx.build.id,
        )
        if patch:
            (ctx.root / "provenance" / "repair.patch").write_text(patch, encoding="utf-8")
        report = await run_validation(ctx.sandbox, ctx.root, categories=categories)
    if not report.passed:
        await put_artifact(
            ctx.db,
            project_id=ctx.project.id,
            kind="validation-failure",
            data=report.as_dict(),
            build_id=ctx.build.id,
        )
        raise BuildValidationError(
            "validation failed",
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
    base = await run_validation(ctx.sandbox, ctx.root, categories=("security",))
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
    denied = [license for license in licenses if license in {"GPL-3.0-only", "AGPL-3.0-only", "SSPL-1.0"}]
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
    ]
    report = ValidationReport(checks=[*base.checks, *extra])
    ctx.validation = ValidationReport(
        checks=[*(ctx.validation.checks if ctx.validation else []), *report.checks]
    )
    if not report.passed:
        raise BuildValidationError(
            "security validation failed",
            details={"failures": [check.name for check in report.failures]},
        )


async def _stage_end_to_end_validation(ctx: BuildContext) -> None:
    result = await run_sandbox_check(
        ctx.sandbox,
        name="application-start",
        category="end_to_end",
        argv=["node", "dist/index.js"],
        workspace=ctx.root,
    )
    ctx.validation = ValidationReport(
        checks=[*(ctx.validation.checks if ctx.validation else []), result]
    )
    if not result.passed:
        raise BuildValidationError("the assembled application did not start", details={"output": result.output})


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
    for result in ctx.extractions.values():
        files.extend(result.file_provenance)
        transformations.extend(result.transformations)

    validation = ctx.validation or ValidationReport()
    manifest = build_manifest(
        project_id=ctx.project.id,
        build_id=ctx.build.id,
        blueprint_version=ctx.version.version,
        target={
            "language": str(ctx.blueprint.architecture.stack.get("language") or "typescript"),
            "runtime": str(ctx.blueprint.architecture.stack.get("runtime") or "node"),
        },
        files=files,
        transformations=transformations,
        validation=ValidationSummary(
            build_passed=validation.by_category("build") or validation.passed,
            unit_tests_passed=validation.by_category("static"),
            integration_tests_passed=validation.by_category("integration"),
            end_to_end_passed=validation.by_category("end_to_end"),
            details={check.name: "passed" if check.passed else "failed" for check in validation.checks},
        ),
        dependency_lock_hashes={},
        configuration_hash=ctx.version.document.get("schema_version", "1.0"),
    )
    (ctx.root / "BUILD_MANIFEST.json").write_text(
        manifest.model_dump_json(indent=2), encoding="utf-8"
    )
    (ctx.root / "THIRD_PARTY_NOTICES.md").write_text(
        render_third_party_notices(manifest), encoding="utf-8"
    )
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
