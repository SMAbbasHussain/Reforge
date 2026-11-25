"""Build Mode endpoints (docs 17.1, 20.1-20.5)."""

from __future__ import annotations

from fastapi import APIRouter
from sqlalchemy import select

from reforge_api.api.deps import CurrentUser, OwnedBuild, OwnedProject, SessionDep
from reforge_api.api.schemas import AgentTaskOut, ArtifactOut, BuildCreateRequest, BuildOut
from reforge_api.domain.enums import BuildStatus, ProjectStatus
from reforge_api.domain.models import AgentTask, Artifact, Build, Project
from reforge_api.domain.projects import transition_project
from reforge_api.events.bus import publish
from reforge_api.events.types import EventType
from reforge_api.shared.errors import Conflict
from reforge_api.shared.time import utcnow
from reforge_api.workflows.build import run_build, schedule_build, start_build

router = APIRouter(prefix="/api", tags=["builds"])


@router.post("/projects/{project_id}/builds", response_model=BuildOut, status_code=201)
async def create_build(
    payload: BuildCreateRequest, project: OwnedProject, db: SessionDep, user: CurrentUser
):
    build = await start_build(db, project, idempotency_key=payload.idempotency_key)
    await db.commit()
    await db.refresh(build)
    if payload.auto_start:
        schedule_build(build.id)
    return build


@router.get("/projects/{project_id}/builds", response_model=list[BuildOut])
async def list_builds(project: OwnedProject, db: SessionDep):
    statement = (
        select(Build).where(Build.project_id == project.id).order_by(Build.created_at.desc())
    )
    return list((await db.execute(statement)).scalars().all())


@router.get("/builds/{build_id}", response_model=BuildOut)
async def get_build(build: OwnedBuild):
    return build


@router.post("/builds/{build_id}/run", response_model=BuildOut)
async def run_build_inline(build: OwnedBuild, db: SessionDep):
    """Synchronous run used by operators and tests; the UI uses the background start."""
    result = await run_build(db, build.id)
    await db.refresh(result)
    return result


@router.post("/builds/{build_id}/pause", response_model=BuildOut)
async def pause_build(build: OwnedBuild, db: SessionDep):
    if build.status != BuildStatus.RUNNING.value:
        raise Conflict(f"build is {build.status}; only running builds can be paused")
    build.pause_requested = True
    await db.commit()
    await db.refresh(build)
    return build


@router.post("/builds/{build_id}/resume", response_model=BuildOut)
async def resume_build(build: OwnedBuild, db: SessionDep):
    if build.status not in {BuildStatus.PAUSED.value, BuildStatus.PENDING.value}:
        raise Conflict(f"build is {build.status}; only paused builds can be resumed")
    build.pause_requested = False
    build.cancel_requested = False
    await db.commit()
    schedule_build(build.id)
    await db.refresh(build)
    return build


@router.post("/builds/{build_id}/cancel", response_model=BuildOut)
async def cancel_build(build: OwnedBuild, db: SessionDep):
    if build.status in {
        BuildStatus.COMPLETED.value,
        BuildStatus.CANCELLED.value,
        BuildStatus.FAILED.value,
    }:
        raise Conflict(f"build is already {build.status}")
    if build.status == BuildStatus.PENDING.value:
        # Nothing is running yet, so a flag would never be observed: finish the
        # build here instead of leaving it pending and blocking new builds.
        build.status = BuildStatus.CANCELLED.value
        build.completed_at = utcnow()
        build.failure_summary = "cancelled before start"
        project = await db.get(Project, build.project_id)
        if project is not None and project.status in {
            ProjectStatus.BUILDING.value,
            ProjectStatus.TESTING.value,
        }:
            await transition_project(db, project, ProjectStatus.CANCELLED, reason="build cancelled")
        await publish(
            db,
            project_id=build.project_id,
            event_type=EventType.BUILD_CANCELLED,
            payload={"build_id": build.id, "stage": build.current_stage},
            build_id=build.id,
        )
    else:
        build.cancel_requested = True
    await db.commit()
    await db.refresh(build)
    return build


@router.get("/builds/{build_id}/tasks", response_model=list[AgentTaskOut])
async def build_tasks(build: OwnedBuild, db: SessionDep):
    statement = (
        select(AgentTask)
        .where(AgentTask.build_id == build.id)
        .order_by(AgentTask.created_at.asc())
    )
    return list((await db.execute(statement)).scalars().all())


@router.get("/builds/{build_id}/artifacts", response_model=list[ArtifactOut])
async def build_artifacts(build: OwnedBuild, db: SessionDep):
    statement = (
        select(Artifact)
        .where(Artifact.build_id == build.id)
        .order_by(Artifact.created_at.asc())
    )
    return list((await db.execute(statement)).scalars().all())
