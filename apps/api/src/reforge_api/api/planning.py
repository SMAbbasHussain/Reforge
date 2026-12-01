"""Planning Mode API (docs 6, 17.1)."""

from __future__ import annotations

from fastapi import APIRouter

from reforge_api.api.deps import CurrentUser, OwnedProject, SessionDep
from reforge_api.api.schemas import PlanningResultOut, PlanningStartRequest
from reforge_api.providers.llm.byok import resolve_llm_for_project
from reforge_api.workflows.planning import run_planning

router = APIRouter(prefix="/api", tags=["planning"])


@router.post("/projects/{project_id}/planning/start", response_model=PlanningResultOut)
async def start_planning(
    payload: PlanningStartRequest,
    project: OwnedProject,
    db: SessionDep,
    user: CurrentUser,
):
    resolution = await resolve_llm_for_project(db, project)
    workflow, version = await run_planning(
        db,
        project,
        idea=payload.idea,
        constraints=payload.constraints,
        repository_urls=payload.repository_urls,
        llm=resolution.provider,
    )
    document = (version.document if version else {}) or {}
    return PlanningResultOut(
        workflow_id=workflow.id,
        status=workflow.status,
        blueprint_version_id=version.id if version else None,
        version=version.version if version else None,
        modules=[module.get("id", "") for module in document.get("modules", [])],
        requirements=len(document.get("requirements", [])),
        open_questions=document.get("open_questions", []),
    )
