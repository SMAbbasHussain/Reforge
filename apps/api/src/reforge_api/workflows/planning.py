"""Planning Mode workflow (docs 6.1, 6.5, 15.4).

Research only: the workflow runs inside `planning_mode()`, so any clone,
install or execution attempt raises `PlanningModeViolation`.
"""

from __future__ import annotations

from typing import Any

from reforge_blueprint_schema import validate_blueprint
from reforge_observability import bind_context, get_logger
from sqlalchemy.ext.asyncio import AsyncSession

from reforge_api.agents.base import finish_task, start_task
from reforge_api.agents.planning import (
    PlanningAgent,
    derive_questions,
    infer_project_name,
    normalize_repository_urls,
)
from reforge_api.domain.artifacts import put_artifact
from reforge_api.domain.blueprints import create_version
from reforge_api.domain.enums import AgentType, ProjectStatus, WorkflowKind, WorkflowStatus
from reforge_api.domain.models import BlueprintVersion, Project, Workflow
from reforge_api.domain.projects import transition_project
from reforge_api.events.bus import publish
from reforge_api.events.types import EventType
from reforge_api.providers.llm import LLMProvider, get_llm_provider
from reforge_api.security.policies import planning_mode
from reforge_api.shared.errors import NotFound, ReforgeError
from reforge_api.shared.ids import new_id
from reforge_api.shared.time import utcnow
from reforge_api.workflows.graph import run_linear_graph

log = get_logger(__name__)

NODE_SEQUENCE = ["intake", "clarify", "requirements", "decompose", "architecture", "synthesize", "record"]


async def run_planning(
    db: AsyncSession,
    project: Project,
    *,
    idea: str | None = None,
    constraints: dict[str, str] | None = None,
    repository_urls: list[str] | None = None,
    resume_workflow_id: str | None = None,
    llm: LLMProvider | None = None,
) -> tuple[Workflow, BlueprintVersion | None]:
    """Run or resume a planning workflow and return the resulting blueprint version."""
    bind_context(project_id=project.id)
    agent = PlanningAgent(llm or get_llm_provider())

    workflow: Workflow
    state: dict[str, Any]
    if resume_workflow_id:
        loaded = await db.get(Workflow, resume_workflow_id)
        if loaded is None:
            raise NotFound(f"workflow {resume_workflow_id} does not exist")
        workflow = loaded
        state = dict(workflow.state or {})
        workflow.status = WorkflowStatus.RUNNING.value
    else:
        workflow = Workflow(
            id=new_id("wfl"),
            project_id=project.id,
            kind=WorkflowKind.PLANNING.value,
            status=WorkflowStatus.RUNNING.value,
            state={},
        )
        db.add(workflow)
        await db.flush()
        planning_constraints = dict(constraints or {})
        planning_constraints.setdefault("target_license", project.target_license or "PROPRIETARY")
        state = {
            "idea": (idea or project.description or "").strip(),
            "constraints": planning_constraints,
            "user_repositories": normalize_repository_urls(repository_urls),
            "completed": [],
        }
        if not project.description and idea:
            project.description = idea.strip()[:4000]

    if not state.get("idea"):
        raise ReforgeError("planning requires a product idea", code="idea_required")

    if project.status == ProjectStatus.DRAFT.value:
        await transition_project(db, project, ProjectStatus.PLANNING)
    elif project.status not in {ProjectStatus.PLANNING.value, ProjectStatus.AWAITING_APPROVAL.value}:
        await transition_project(db, project, ProjectStatus.PLANNING, reason="re-planning")

    workflow.state = state
    workflow.current_node = "intake"
    bind_context(workflow_id=workflow.id)
    await publish(
        db,
        project_id=project.id,
        event_type=EventType.PLANNING_STARTED,
        payload={"workflow_id": workflow.id, "idea": state["idea"][:500]},
        workflow_id=workflow.id,
    )
    await db.commit()

    async def persist_state(node_name: str, current: dict[str, Any]) -> None:
        workflow.current_node = node_name
        workflow.state = {
            key: current[key]
            for key in (
                "idea",
                "constraints",
                "user_repositories",
                "requirements",
                "modules",
                "module_dependencies",
                "architecture",
                "presentation",
                "risks",
                "questions",
                "blueprint",
                "blueprint_version_id",
                "blueprint_artifact_id",
                "completed",
                "error",
            )
            if key in current
        }
        await db.commit()
        await publish(
            db,
            project_id=project.id,
            event_type=EventType.PLANNING_NODE_COMPLETED,
            payload={"node": node_name, "completed": workflow.state.get("completed")},
            workflow_id=workflow.id,
        )
        await db.commit()

    async def node_intake(current: dict[str, Any]) -> dict[str, Any]:
        task = await start_task(
            db,
            project_id=project.id,
            workflow_id=workflow.id,
            agent_type=AgentType.PLANNING,
            task_type="intake",
        )
        idea = str(current["idea"]).strip()
        if len(idea) < 3:
            raise ReforgeError("idea is too short to plan", code="idea_too_short")
        await finish_task(db, task)
        return {"idea": idea, "project_name": infer_project_name(idea)}

    async def node_clarify(current: dict[str, Any]) -> dict[str, Any]:
        task = await start_task(
            db,
            project_id=project.id,
            workflow_id=workflow.id,
            agent_type=AgentType.PLANNING,
            task_type="clarify",
        )
        questions = derive_questions(str(current["idea"]), current.get("modules") or [])
        await finish_task(db, task)
        return {"questions": questions}

    async def node_requirements(current: dict[str, Any]) -> dict[str, Any]:
        task = await start_task(
            db,
            project_id=project.id,
            workflow_id=workflow.id,
            agent_type=AgentType.PLANNING,
            task_type="requirements",
        )
        requirements = await agent.requirements(str(current["idea"]))
        artifact = await put_artifact(
            db,
            project_id=project.id,
            kind="requirements",
            data={"requirements": requirements},
            created_by_task_id=task.id,
        )
        await finish_task(db, task, result_artifact_id=artifact.id)
        await publish(
            db,
            project_id=project.id,
            event_type=EventType.REQUIREMENTS_UPDATED,
            payload={"count": len(requirements), "artifact_id": artifact.id},
            workflow_id=workflow.id,
        )
        return {"requirements": requirements}

    async def node_decompose(current: dict[str, Any]) -> dict[str, Any]:
        task = await start_task(
            db,
            project_id=project.id,
            workflow_id=workflow.id,
            agent_type=AgentType.PLANNING,
            task_type="decomposition",
        )
        modules, dependencies = await agent.decomposition(str(current["idea"]))
        artifact = await put_artifact(
            db,
            project_id=project.id,
            kind="module-decomposition",
            data={"modules": modules, "module_dependencies": dependencies},
            created_by_task_id=task.id,
        )
        await finish_task(db, task, result_artifact_id=artifact.id)
        await publish(
            db,
            project_id=project.id,
            event_type=EventType.MODULE_DECOMPOSED,
            payload={"modules": [module["id"] for module in modules], "artifact_id": artifact.id},
            workflow_id=workflow.id,
        )
        return {"modules": modules, "module_dependencies": dependencies}

    async def node_architecture(current: dict[str, Any]) -> dict[str, Any]:
        task = await start_task(
            db,
            project_id=project.id,
            workflow_id=workflow.id,
            agent_type=AgentType.PLANNING,
            task_type="architecture",
        )
        architecture = await agent.architecture(
            str(current["idea"]),
            current.get("modules") or [],
            dict(current.get("constraints") or {}),
        )
        await finish_task(db, task)
        return {
            "architecture": architecture,
            "risks": architecture.get("risks", []),
            "questions": (
                list(current.get("questions") or []) + list(architecture.get("open_questions") or [])
            )[:5],
        }

    async def node_synthesize(current: dict[str, Any]) -> dict[str, Any]:
        task = await start_task(
            db,
            project_id=project.id,
            workflow_id=workflow.id,
            agent_type=AgentType.PLANNING,
            task_type="blueprint_synthesis",
        )
        presentation = await agent.presentation(
            idea=str(current["idea"]),
            requirements=current.get("requirements") or [],
            modules=current.get("modules") or [],
        )
        document = agent.assemble(
            idea=str(current["idea"]),
            constraints=dict(current.get("constraints") or {}),
            requirements=current.get("requirements") or [],
            modules=current.get("modules") or [],
            dependencies=current.get("module_dependencies") or [],
            architecture=current.get("architecture") or {},
            questions=current.get("questions") or [],
            presentation=presentation,
            user_repositories=current.get("user_repositories") or [],
        )
        blueprint = validate_blueprint(document)
        artifact = await put_artifact(
            db,
            project_id=project.id,
            kind="blueprint-draft",
            data=blueprint.model_dump(mode="json"),
            created_by_task_id=task.id,
        )
        await finish_task(db, task, result_artifact_id=artifact.id)
        return {
            "presentation": presentation,
            "blueprint": blueprint.model_dump(mode="json"),
        }

    async def node_record(current: dict[str, Any]) -> dict[str, Any]:
        document = current.get("blueprint")
        if not document:
            raise ReforgeError("blueprint synthesis produced no document")
        version, blueprint, diff = await create_version(
            db, project, document=document, created_by="planning-agent"
        )
        artifact = await put_artifact(
            db,
            project_id=project.id,
            kind="blueprint",
            data=blueprint.model_dump(mode="json"),
            metadata={"blueprint_version_id": version.id, "version": version.version},
        )
        workflow.state = {**(workflow.state or {}), "blueprint_version_id": version.id}
        return {
            "blueprint": blueprint.model_dump(mode="json"),
            "blueprint_artifact_id": artifact.id,
            "blueprint_version_id": version.id,
        }

    nodes = [
        ("intake", node_intake),
        ("clarify", node_clarify),
        ("requirements", node_requirements),
        ("decompose", node_decompose),
        ("architecture", node_architecture),
        ("synthesize", node_synthesize),
        ("record", node_record),
    ]

    try:
        with planning_mode():
            result = await run_linear_graph(
                name="planning", nodes=nodes, state=state, on_node_complete=persist_state
            )
    except Exception as exc:
        workflow.status = WorkflowStatus.FAILED.value
        workflow.error = str(exc)[:2000]
        workflow.updated_at = utcnow()
        await db.flush()
        if isinstance(exc, ReforgeError):
            await publish(
                db,
                project_id=project.id,
                event_type=EventType.PLANNING_COMPLETED,
                payload={"status": "failed", "error": str(exc)[:500]},
                workflow_id=workflow.id,
            )
            await transition_project(db, project, ProjectStatus.FAILED, reason="planning failed")
            await db.commit()
            raise
        await publish(
            db,
            project_id=project.id,
            event_type=EventType.PLANNING_COMPLETED,
            payload={"status": "failed", "error": str(exc)[:500]},
            workflow_id=workflow.id,
        )
        if project.status == ProjectStatus.PLANNING.value:
            await transition_project(db, project, ProjectStatus.FAILED, reason="planning error")
        await db.commit()
        raise ReforgeError(f"planning failed: {exc}", code="planning_failed") from exc

    workflow.status = WorkflowStatus.COMPLETED.value
    workflow.state = {**(workflow.state or {}), "completed": result.get("completed", [])}
    workflow.current_node = "record"
    workflow.updated_at = utcnow()
    await db.flush()

    version = None
    version_id = (workflow.state or {}).get("blueprint_version_id") or (
        project.current_blueprint_version_id
    )
    if version_id:
        from reforge_api.domain.blueprints import get_version

        version = await get_version(db, version_id)

    await publish(
        db,
        project_id=project.id,
        event_type=EventType.PLANNING_COMPLETED,
        payload={
            "status": "completed",
            "blueprint_version_id": version.id if version else None,
            "modules": len(result.get("modules") or []),
            "requirements": len(result.get("requirements") or []),
        },
        workflow_id=workflow.id,
    )
    await db.commit()
    log.info("planning_completed", workflow_id=workflow.id, modules=len(result.get("modules") or []))
    return workflow, version
