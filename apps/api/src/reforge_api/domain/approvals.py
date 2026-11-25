"""Approval gates (docs 15.1-15.4).

Approval rows are immutable once decided. Build Mode cannot start without a
granted approval bound to the exact blueprint version it will use.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from reforge_api.domain.enums import ApprovalStatus, ApprovedStage
from reforge_api.domain.models import Approval, BlueprintVersion, Project
from reforge_api.events.bus import publish
from reforge_api.events.types import EventType
from reforge_api.shared.errors import ApprovalRequired, Conflict, NotFound
from reforge_api.shared.ids import new_id
from reforge_api.shared.time import utcnow


async def request_approval(
    db: AsyncSession,
    project: Project,
    *,
    approval_type: ApprovedStage | str,
    payload: dict[str, Any] | None = None,
    blueprint_version_id: str | None = None,
    build_id: str | None = None,
    workflow_id: str | None = None,
    subject_artifact_id: str | None = None,
) -> Approval:
    approval = Approval(
        id=new_id("apr"),
        project_id=project.id,
        workflow_id=workflow_id,
        build_id=build_id,
        approval_type=ApprovedStage(approval_type).value,
        subject_artifact_id=subject_artifact_id,
        subject_blueprint_version_id=blueprint_version_id,
        status=ApprovalStatus.PENDING.value,
        payload=payload or {},
    )
    db.add(approval)
    await db.flush()
    await publish(
        db,
        project_id=project.id,
        event_type=EventType.APPROVAL_REQUESTED,
        payload={
            "approval_id": approval.id,
            "approval_type": approval.approval_type,
            "blueprint_version_id": blueprint_version_id,
        },
        workflow_id=workflow_id,
        build_id=build_id,
    )
    return approval


async def decide(
    db: AsyncSession,
    approval_id: str,
    *,
    user_id: str,
    decision: str,
    comment: str | None = None,
) -> Approval:
    approval = await db.get(Approval, approval_id)
    if approval is None:
        raise NotFound(f"approval {approval_id} does not exist")
    if approval.status != ApprovalStatus.PENDING.value:
        raise Conflict(
            "approval decision is immutable",
            details={"status": approval.status},
        )
    if decision not in {ApprovalStatus.GRANTED.value, ApprovalStatus.REJECTED.value}:
        raise Conflict("decision must be 'granted' or 'rejected'")

    approval.status = decision
    approval.decision = decision
    approval.decided_by = user_id
    approval.decided_at = utcnow()
    approval.decision_comment = comment
    await db.flush()
    await publish(
        db,
        project_id=approval.project_id,
        event_type=EventType.APPROVAL_GRANTED
        if decision == ApprovalStatus.GRANTED.value
        else EventType.APPROVAL_REJECTED,
        payload={
            "approval_id": approval.id,
            "approval_type": approval.approval_type,
            "comment": comment,
        },
    )
    return approval


async def list_approvals(db: AsyncSession, project_id: str) -> list[Approval]:
    statement = (
        select(Approval).where(Approval.project_id == project_id).order_by(Approval.requested_at.desc())
    )
    return list((await db.execute(statement)).scalars().all())


async def granted_approval_for(
    db: AsyncSession, project_id: str, blueprint_version_id: str, approval_type: ApprovedStage | str
) -> Approval | None:
    statement = select(Approval).where(
        Approval.project_id == project_id,
        Approval.subject_blueprint_version_id == blueprint_version_id,
        Approval.approval_type == ApprovedStage(approval_type).value,
        Approval.status == ApprovalStatus.GRANTED.value,
    )
    return (await db.execute(statement)).scalars().first()


async def require_approved_blueprint(db: AsyncSession, project: Project) -> BlueprintVersion:
    """Build Mode entry gate: a granted, version-bound blueprint approval."""
    version = None
    if project.current_blueprint_version_id:
        version = await db.get(BlueprintVersion, project.current_blueprint_version_id)
    if version is None:
        raise ApprovalRequired(
            "no blueprint exists for this project",
            details={"project_id": project.id},
        )
    approval = await granted_approval_for(db, project.id, version.id, ApprovedStage.BLUEPRINT)
    if approval is None:
        raise ApprovalRequired(
            "the current blueprint version has not been approved",
            details={"project_id": project.id, "blueprint_version_id": version.id},
        )
    return version


async def has_granted_approval(
    db: AsyncSession, project_id: str, approval_type: ApprovedStage | str
) -> bool:
    statement = select(Approval).where(
        Approval.project_id == project_id,
        Approval.approval_type == ApprovedStage(approval_type).value,
        Approval.status == ApprovalStatus.GRANTED.value,
    )
    return (await db.execute(statement)).scalars().first() is not None
