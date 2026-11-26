"""Discovery workflow for every module of the current blueprint (docs 6.1, 7)."""

from __future__ import annotations

from typing import Any

from reforge_observability import bind_context, get_logger
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from reforge_api.agents.discovery import DiscoveryAgent, DiscoveryBudget, selection_output
from reforge_api.domain.artifacts import put_artifact
from reforge_api.domain.blueprints import get_current_version, load_document
from reforge_api.domain.enums import WorkflowKind, WorkflowStatus
from reforge_api.domain.models import CandidateEvaluation, Project, Workflow
from reforge_api.events.bus import publish
from reforge_api.events.types import EventType
from reforge_api.providers import get_repository_provider
from reforge_api.settings import get_settings
from reforge_api.shared.errors import NotFound
from reforge_api.shared.ids import new_id
from reforge_api.shared.time import utcnow

log = get_logger(__name__)


async def run_discovery(
    db: AsyncSession,
    project: Project,
    *,
    max_candidates_per_module: int | None = None,
    language: str | None = None,
) -> dict[str, Any]:
    settings = get_settings()
    version = await get_current_version(db, project)
    if version is None:
        raise NotFound("project has no blueprint to discover candidates for")
    blueprint = load_document(version)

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
    if language is None and blueprint.architecture.stack.get("language") == "typescript":
        language = "typescript"
    summary: dict[str, Any] = {"modules": {}, "budgets": {}, "selection": {}, "artifacts": []}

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
