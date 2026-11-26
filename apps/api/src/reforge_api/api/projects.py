"""Project endpoints (docs 17.1)."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from reforge_api.api.deps import CurrentUser, OwnedProject, SessionDep
from reforge_api.api.schemas import (
    AgentTaskOut,
    ArtifactOut,
    CandidateDetailOut,
    MessageOut,
    ProjectCreate,
    ProjectOut,
    ProjectUpdate,
    RepositoryOut,
)
from reforge_api.db import get_session_factory
from reforge_api.domain import projects as project_service
from reforge_api.domain.models import AgentTask, Artifact, CandidateEvaluation, Event, Repository
from reforge_api.events.sse import event_stream
from reforge_api.shared.errors import NotFound

router = APIRouter(prefix="/api", tags=["projects"])


@router.post("/projects", response_model=ProjectOut, status_code=201)
async def create_project(payload: ProjectCreate, db: SessionDep, user: CurrentUser):
    project = await project_service.create_project(
        db,
        owner_id=user.id,
        name=payload.name,
        description=payload.description,
        target_license=payload.target_license,
        target_chassis=payload.target_chassis,
        canonical_schema=payload.canonical_schema,
    )
    await db.commit()
    return project


@router.get("/projects", response_model=list[ProjectOut])
async def list_projects(db: SessionDep, user: CurrentUser):
    return await project_service.list_projects(db, user.id)


@router.get("/projects/{project_id}", response_model=ProjectOut)
async def get_project(project: OwnedProject):
    return project


@router.patch("/projects/{project_id}", response_model=ProjectOut)
async def update_project(payload: ProjectUpdate, project: OwnedProject, db: SessionDep):
    updated = await project_service.update_project(
        db, project, name=payload.name, description=payload.description
    )
    await db.commit()
    return updated


@router.delete("/projects/{project_id}", response_model=MessageOut)
async def delete_project(project: OwnedProject, db: SessionDep):
    await project_service.delete_project(db, project)
    await db.commit()
    return MessageOut(message="project deleted")


@router.get("/projects/{project_id}/events")
async def stream_project_events(
    project: OwnedProject,
    request: Request,
    session_factory: Annotated[
        async_sessionmaker[AsyncSession], Depends(get_session_factory)
    ],
    last_event_id: Annotated[str | None, Header(alias="Last-Event-ID")] = None,
    last_event_id_query: Annotated[str | None, Query(alias="last_event_id")] = None,
):
    return StreamingResponse(
        event_stream(
            session_factory,
            project_id=project.id,
            # The header is what EventSource sends on reconnect; the query
            # parameter keeps resume working through proxies that drop it.
            last_event_id=last_event_id or last_event_id_query,
            is_disconnected=request.is_disconnected,
        ),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "Connection": "keep-alive"},
    )


@router.get("/projects/{project_id}/candidates", response_model=list[CandidateDetailOut])
async def list_candidates(project: OwnedProject, db: SessionDep, module_id: str | None = None):
    statement = (
        select(CandidateEvaluation, Repository)
        .join(Repository, Repository.id == CandidateEvaluation.repository_id)
        .where(CandidateEvaluation.project_id == project.id)
        .order_by(CandidateEvaluation.module_id, CandidateEvaluation.rank)
    )
    if module_id:
        statement = statement.where(CandidateEvaluation.module_id == module_id)
    rows = (await db.execute(statement)).all()
    return [
        CandidateDetailOut(
            id=evaluation.id,
            module_id=evaluation.module_id,
            repository_id=evaluation.repository_id,
            decision=evaluation.decision,
            rank=evaluation.rank,
            chassis_alignment=evaluation.chassis_alignment,
            scores=evaluation.scores,
            evidence=evaluation.evidence,
            decision_reason=evaluation.decision_reason,
            repository=RepositoryOut.model_validate(repository, from_attributes=True),
        )
        for evaluation, repository in rows
    ]


@router.get("/projects/{project_id}/artifacts", response_model=list[ArtifactOut])
async def list_artifacts(project: OwnedProject, db: SessionDep, kind: str | None = None):
    statement = select(Artifact).where(Artifact.project_id == project.id).order_by(Artifact.created_at.desc())
    if kind:
        statement = statement.where(Artifact.kind == kind)
    return list((await db.execute(statement)).scalars().all())


@router.get("/projects/{project_id}/activity", response_model=list[AgentTaskOut])
async def list_activity(project: OwnedProject, db: SessionDep, limit: int = 100):
    statement = (
        select(AgentTask)
        .where(AgentTask.project_id == project.id)
        .order_by(AgentTask.created_at.desc())
        .limit(min(limit, 500))
    )
    return list((await db.execute(statement)).scalars().all())


@router.get("/projects/{project_id}/events/replay")
async def replay_events(project: OwnedProject, db: SessionDep, limit: int = 200):
    statement = (
        select(Event)
        .where(Event.project_id == project.id)
        .order_by(Event.created_at.desc())
        .limit(min(limit, 500))
    )
    rows = list((await db.execute(statement)).scalars().all())
    if not rows:
        raise NotFound("no events recorded for this project")
    return [
        {
            "id": event.id,
            "type": event.event_type,
            "payload": event.payload,
            "created_at": event.created_at.isoformat() if event.created_at else None,
        }
        for event in reversed(rows)
    ]
