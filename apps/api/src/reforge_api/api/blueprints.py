"""Blueprint endpoints (docs 5.3-5.5, 15.4)."""

from __future__ import annotations

from fastapi import APIRouter
from sqlalchemy import select

from reforge_api.api.deps import (
    CurrentUser,
    OwnedBlueprint,
    OwnedProject,
    SessionDep,
)
from reforge_api.api.schemas import (
    ApprovalDecisionRequest,
    ApprovalOut,
    BlueprintCreateRequest,
    BlueprintOut,
    DiscoveryRequest,
    DiscoveryResultOut,
)
from reforge_api.domain.approvals import decide, request_approval
from reforge_api.domain.blueprints import create_version, get_current_version, list_versions
from reforge_api.domain.enums import ApprovalStatus, ApprovedStage, ProjectStatus
from reforge_api.domain.models import Approval, Project
from reforge_api.domain.projects import transition_project
from reforge_api.shared.errors import Conflict, NotFound
from reforge_api.workflows.discovery import run_discovery

router = APIRouter(prefix="/api", tags=["blueprints"])


@router.get("/projects/{project_id}/blueprints", response_model=list[BlueprintOut])
async def list_project_blueprints(project: OwnedProject, db: SessionDep):
    return await list_versions(db, project.id)


@router.get("/blueprints/{blueprint_id}", response_model=BlueprintOut)
async def get_blueprint(version: OwnedBlueprint):
    return version


@router.patch("/blueprints/{blueprint_id}", response_model=BlueprintOut, status_code=201)
async def edit_blueprint(
    payload: BlueprintCreateRequest, version: OwnedBlueprint, db: SessionDep, user: CurrentUser
):
    project = await db.get(Project, version.project_id)
    if project is None:
        raise NotFound("blueprint project no longer exists")
    new_version, _, _ = await create_version(
        db, project, document=payload.document, created_by=payload.created_by or "user"
    )
    await db.commit()
    await db.refresh(new_version)
    return new_version


@router.post("/blueprints/{blueprint_id}/approve", response_model=ApprovalOut)
async def approve_blueprint(
    payload: ApprovalDecisionRequest,
    version: OwnedBlueprint,
    db: SessionDep,
    user: CurrentUser,
):
    project = await db.get(Project, version.project_id)
    if project is None:
        raise NotFound("blueprint project no longer exists")
    current = await get_current_version(db, project)
    if current is None or current.id != version.id:
        raise Conflict(
            "only the current blueprint version can be approved",
            details={"current": current.id if current else None},
        )
    existing = (
        await db.execute(
            select(Approval).where(
                Approval.project_id == project.id,
                Approval.approval_type == ApprovedStage.BLUEPRINT.value,
                Approval.subject_blueprint_version_id == version.id,
            )
        )
    ).scalars().first()
    if existing is not None and existing.status != "pending":
        raise Conflict("this blueprint version has already been decided")
    approval = existing or await request_approval(
        db,
        project,
        approval_type=ApprovedStage.BLUEPRINT,
        blueprint_version_id=version.id,
        payload={
            "decision_required": "Approve the blueprint so Build Mode can start",
            "why": "Build Mode extracts and integrates third-party source",
            "proposed": {
                "version": version.version,
                "modules": [module.get("id") for module in version.document.get("modules", [])],
                "stack": version.document.get("architecture", {}).get("stack", {}),
            },
            "alternatives": ["edit the blueprint to create a new version"],
            "risks": version.document.get("risks", []),
        },
    )
    decided = await decide(
        db, approval.id, user_id=user.id, decision=payload.decision, comment=payload.comment
    )
    if (
        decided.status == ApprovalStatus.GRANTED.value
        and project.status == ProjectStatus.AWAITING_APPROVAL.value
    ):
        await transition_project(db, project, ProjectStatus.APPROVED, reason="blueprint approved")
    await db.commit()
    await db.refresh(decided)
    return decided


@router.post("/blueprints/{blueprint_id}/discovery", response_model=DiscoveryResultOut)
async def discover_candidates(
    payload: DiscoveryRequest, version: OwnedBlueprint, db: SessionDep, user: CurrentUser
):
    project = await db.get(Project, version.project_id)
    if project is None:
        raise NotFound("blueprint project no longer exists")
    current = await get_current_version(db, project)
    if current is None or current.id != version.id:
        raise Conflict("discovery runs against the current blueprint version")
    summary = await run_discovery(
        db,
        project,
        max_candidates_per_module=payload.max_candidates_per_module,
        language=payload.language,
        repository_urls=payload.repository_urls,
    )
    return DiscoveryResultOut(
        modules=summary.get("modules", {}),
        selection=summary.get("selection", {}),
        budgets=summary.get("budgets", {}),
        reuse_plans=summary.get("reuse_plans", {}),
        reuse_changes=summary.get("reuse_changes", []),
        blueprint_version_id=summary.get("blueprint_version_id"),
        blueprint_version=summary.get("blueprint_version"),
        requires_approval=bool(summary.get("requires_approval")),
    )
