"""Discovery workflow for every module of the current blueprint (docs 6.1, 7)."""

from __future__ import annotations

from typing import Any

from reforge_observability import bind_context, get_logger
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from reforge_api.agents.discovery import DiscoveryAgent, DiscoveryBudget, selection_output
from reforge_api.agents.planning import normalize_repository_urls
from reforge_api.discovery.reuse_plan import apply_reuse_plans, plan_module_integration
from reforge_api.domain.artifacts import put_artifact
from reforge_api.domain.blueprints import create_version, get_current_version, load_document
from reforge_api.domain.enums import CandidateDecision, WorkflowKind, WorkflowStatus
from reforge_api.domain.models import CandidateEvaluation, Project, Repository, Workflow
from reforge_api.events.bus import publish
from reforge_api.events.types import EventType
from reforge_api.providers import get_repository_provider
from reforge_api.settings import get_settings
from reforge_api.shared.errors import NotFound
from reforge_api.shared.ids import new_id
from reforge_api.shared.time import utcnow

log = get_logger(__name__)


async def consolidate_user_repository_evaluations(
    db: AsyncSession, blueprint_version_id: str
) -> None:
    """Deduplicate user-supplied repo rejections across modules so each link reports cleanly.

    - If a user-provided repo was usable (shortlisted/needs_review/selected) for at least one
      module, remove noisy 'rejected' rows on unrelated modules.
    - If a user-provided repo was rejected for every module, keep a single clear consolidated
      rejection row so the user sees why it could not be used without N duplicates.
    """
    rows = list(
        (
            await db.execute(
                select(CandidateEvaluation)
                .where(CandidateEvaluation.blueprint_version_id == blueprint_version_id)
                .order_by(CandidateEvaluation.module_id, CandidateEvaluation.rank)
            )
        ).scalars().all()
    )
    by_repo: dict[str, list[CandidateEvaluation]] = {}
    for row in rows:
        if (row.evidence or {}).get("user_supplied"):
            by_repo.setdefault(row.repository_id, []).append(row)

    for repo_rows in by_repo.values():
        usable = [r for r in repo_rows if r.decision != CandidateDecision.REJECTED.value]
        rejected = [r for r in repo_rows if r.decision == CandidateDecision.REJECTED.value]
        if usable:
            for item in rejected:
                await db.delete(item)
            # If the user repo matched multiple modules, keep only strong functional matches
            # (or the single highest-fit module) so an auth repo isn't attached to unrelated modules.
            if len(usable) > 1:
                usable.sort(
                    key=lambda r: (
                        float((r.scores or {}).get("functional_fit", 0.0)),
                        float((r.scores or {}).get("total", 0.0)),
                    ),
                    reverse=True,
                )
                best_fit = float((usable[0].scores or {}).get("functional_fit", 0.0))
                for extra in usable[1:]:
                    extra_fit = float((extra.scores or {}).get("functional_fit", 0.0))
                    if extra_fit < max(0.25, best_fit * 0.5):
                        await db.delete(extra)
        elif len(rejected) > 1:
            # Keep the most informative rejection (prefer technical/chassis/access reasons over generic mismatch)
            rejected.sort(
                key=lambda r: (
                    0
                    if "no matching capabilities" not in (r.decision_reason or "").lower()
                    else 1,
                    r.rank,
                )
            )
            keeper = rejected[0]
            if "no matching capabilities" in (keeper.decision_reason or "").lower():
                keeper.decision_reason = (
                    "User-provided repo rejected: no matching capabilities or usable source files "
                    "found for any module in this blueprint."
                )
                keeper.evidence = {
                    **(keeper.evidence or {}),
                    "rejection_reason": keeper.decision_reason,
                }
            for duplicate in rejected[1:]:
                await db.delete(duplicate)
    await db.flush()


async def run_discovery(
    db: AsyncSession,
    project: Project,
    *,
    max_candidates_per_module: int | None = None,
    language: str | None = None,
    repository_urls: list[str] | None = None,
    apply_plans: bool = True,
) -> dict[str, Any]:
    settings = get_settings()
    version = await get_current_version(db, project)
    if version is None:
        raise NotFound("project has no blueprint to discover candidates for")
    blueprint = load_document(version)
    blueprint_user_repos = (blueprint.metadata or {}).get("user_repositories") or []
    user_repositories = normalize_repository_urls(
        [*blueprint_user_repos, *(repository_urls or [])]
    )

    workflow = Workflow(
        id=new_id("wfl"),
        project_id=project.id,
        kind=WorkflowKind.DISCOVERY.value,
        status=WorkflowStatus.RUNNING.value,
        current_node="search",
        state={},
    )
    db.add(workflow)
    await db.flush()
    bind_context(project_id=project.id, workflow_id=workflow.id)

    await publish(
        db,
        project_id=project.id,
        event_type=EventType.REPOSITORY_SEARCH_STARTED,
        payload={"blueprint_version_id": version.id, "modules": blueprint.module_ids()},
        workflow_id=workflow.id,
    )
    await db.commit()

    await db.execute(
        delete(CandidateEvaluation).where(
            CandidateEvaluation.blueprint_version_id == version.id
        )
    )
    await db.flush()

    agent = DiscoveryAgent(get_repository_provider(), settings)
    if language is None:
        from reforge_api.workflows.build import _discovery_language

        language = _discovery_language(blueprint.architecture.stack, project.target_chassis)
    summary: dict[str, Any] = {
        "modules": {},
        "budgets": {},
        "selection": {},
        "reuse_plans": {},
        "blueprint_version_id": version.id,
        "blueprint_version": version.version,
        "requires_approval": False,
        "artifacts": [],
    }
    module_evaluations: dict[str, list[CandidateEvaluation]] = {}

    for module in blueprint.modules:
        budget = DiscoveryBudget(
            max_queries_per_module=settings.discovery_max_queries_per_module,
            max_candidates_per_module=max_candidates_per_module
            or settings.discovery_max_candidates_per_module,
            max_candidates_retained=settings.discovery_max_candidates_retained,
            max_api_inspections_per_module=settings.discovery_max_api_inspections_per_module,
            max_targeted_inspections_per_module=settings.discovery_max_targeted_inspections_per_module,
            max_clones_per_module=settings.discovery_max_clones_per_module,
            language=language or "",
        )
        evaluations = await agent.discover_module(
            db,
            project=project,
            blueprint_version_id=version.id,
            module=module.model_dump(mode="json"),
            budget=budget,
            user_repositories=user_repositories,
        )
        summary["modules"][module.id] = [
            {"candidate_id": item.id, "repository_id": item.repository_id, "rank": item.rank}
            for item in evaluations
        ]
        summary["budgets"][module.id] = {
            "queries": budget.used_queries,
            "candidates": budget.used_candidates,
            "api_inspections": budget.used_api_inspections,
            "clones": budget.used_clones,
            "exhausted": budget.exhausted,
            "notes": budget.notes,
        }
        module_evaluations[module.id] = list(evaluations)
        selection = selection_output(evaluations)
        summary["selection"][module.id] = selection
        if selection.get("requires_approval"):
            from reforge_api.domain.approvals import request_approval
            from reforge_api.domain.enums import ApprovedStage

            await request_approval(
                db,
                project,
                approval_type=ApprovedStage.LICENSE_EXCEPTION,
                payload={
                    "module_id": module.id,
                    "reason": "best candidate has an unclear or restricted license",
                    "selection": selection,
                },
                blueprint_version_id=version.id,
                workflow_id=workflow.id,
            )
        await publish(
            db,
            project_id=project.id,
            event_type=EventType.REPOSITORY_CANDIDATE_FOUND,
            payload={
                "module_id": module.id,
                "candidates": len(evaluations),
                "top": selection.get("recommended"),
            },
            workflow_id=workflow.id,
        )
        await db.commit()

    if user_repositories:
        await consolidate_user_repository_evaluations(db, version.id)
        for module in blueprint.modules:
            rows = (
                await db.execute(
                    select(CandidateEvaluation)
                    .where(
                        CandidateEvaluation.blueprint_version_id == version.id,
                        CandidateEvaluation.module_id == module.id,
                    )
                    .order_by(CandidateEvaluation.rank)
                )
            ).scalars().all()
            module_evaluations[module.id] = list(rows)

    # Decide the reuse-optimal strategy and integration contract while the
    # blueprint is still unapproved, then persist it as a new version. The
    # approval gate keeps rejecting builds until that version is approved.
    plans: dict[str, dict[str, Any]] = {}
    for module in blueprint.modules:
        rows = module_evaluations.get(module.id, [])
        usable = [item for item in rows if item.decision != CandidateDecision.REJECTED.value]
        best = sorted(usable, key=lambda item: item.rank)[0] if usable else None
        repository_url = str(((best.evidence or {}).get("url") if best else None) or "")
        license_spdx = None
        if best is not None:
            repository = await db.get(Repository, best.repository_id)
            license_spdx = repository.license_spdx if repository else None
        plans[module.id] = plan_module_integration(
            module,
            best,
            repository_url=repository_url or None,
            license_spdx=license_spdx,
        )
    summary["reuse_plans"] = plans

    updated_document, changes = apply_reuse_plans(
        blueprint.model_dump(mode="json"), plans
    )
    if apply_plans and changes:
        new_version, _, _ = await create_version(
            db,
            project,
            document=updated_document,
            created_by="reuse-planner",
        )
        for rows in module_evaluations.values():
            for evaluation in rows:
                evaluation.blueprint_version_id = new_version.id
        await db.flush()
        version = new_version
        summary["blueprint_version_id"] = new_version.id
        summary["blueprint_version"] = new_version.version
        summary["requires_approval"] = True
        await publish(
            db,
            project_id=project.id,
            event_type=EventType.BLUEPRINT_EDITED,
            payload={
                "blueprint_version_id": new_version.id,
                "version": new_version.version,
                "created_by": "reuse-planner",
                "reuse_changes": changes,
                "requires_approval": True,
            },
            workflow_id=workflow.id,
        )
    summary["reuse_changes"] = changes

    artifact = await put_artifact(
        db,
        project_id=project.id,
        kind="discovery-report",
        data=summary,
        metadata={"blueprint_version_id": version.id},
    )
    summary["artifacts"].append(artifact.id)

    workflow.status = WorkflowStatus.COMPLETED.value
    workflow.current_node = "report"
    workflow.state = summary
    workflow.updated_at = utcnow()
    await db.flush()
    await publish(
        db,
        project_id=project.id,
        event_type=EventType.REPOSITORY_ANALYSIS_COMPLETED,
        payload={"artifact_id": artifact.id, "modules": len(summary["modules"])},
        workflow_id=workflow.id,
    )
    await db.commit()
    log.info("discovery_completed", project_id=project.id, modules=len(summary["modules"]))
    return summary
