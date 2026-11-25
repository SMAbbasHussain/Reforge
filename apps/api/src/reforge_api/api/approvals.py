"""Approval endpoints (docs 5.14, 15.3)."""

from __future__ import annotations

from fastapi import APIRouter

from reforge_api.api.deps import CurrentUser, OwnedApproval, OwnedProject, SessionDep
from reforge_api.api.schemas import ApprovalDecisionRequest, ApprovalOut
from reforge_api.domain.approvals import decide, list_approvals

router = APIRouter(prefix="/api", tags=["approvals"])


@router.get("/projects/{project_id}/approvals", response_model=list[ApprovalOut])
async def get_project_approvals(project: OwnedProject, db: SessionDep):
    return await list_approvals(db, project.id)


@router.post("/approvals/{approval_id}/decision", response_model=ApprovalOut)
async def decide_approval(
    payload: ApprovalDecisionRequest,
    approval: OwnedApproval,
    db: SessionDep,
    user: CurrentUser,
):
    decided = await decide(
        db,
        approval.id,
        user_id=user.id,
        decision=payload.decision,
        comment=payload.comment,
    )
    await db.commit()
    await db.refresh(decided)
    return decided
