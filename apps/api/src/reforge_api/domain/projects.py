"""Project lifecycle and ownership (docs 5.2, 17.1)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from reforge_api.domain.enums import ProjectStatus
from reforge_api.domain.models import Project
from reforge_api.domain.state_machine import assert_project_transition
from reforge_api.events.bus import publish
from reforge_api.events.types import EventType
from reforge_api.shared.errors import Forbidden, NotFound
from reforge_api.shared.ids import new_id
from reforge_api.shared.time import utcnow


async def create_project(
    db: AsyncSession,
    *,
    owner_id: str,
    name: str,
    description: str = "",
    target_license: str = "PROPRIETARY",
    target_chassis: dict[str, Any] | None = None,
    canonical_schema: dict[str, Any] | None = None,
) -> Project:
    from reforge_blueprint_schema import CanonicalSchema, TargetChassis

    project = Project(
        id=new_id("prj"),
        owner_id=owner_id,
        name=name.strip(),
        description=description,
        target_license=target_license or "PROPRIETARY",
        target_chassis=target_chassis
        if target_chassis is not None
        else TargetChassis().model_dump(mode="json"),
        canonical_schema=canonical_schema
        if canonical_schema is not None
        else CanonicalSchema().model_dump(mode="json"),
        status=ProjectStatus.DRAFT.value,
    )
    db.add(project)
    await db.flush()
    await publish(
        db,
        project_id=project.id,
        event_type=EventType.PROJECT_CREATED,
        payload={"name": project.name, "status": project.status},
    )
    return project


async def get_project(db: AsyncSession, project_id: str, user_id: str) -> Project:
    project = await db.get(Project, project_id)
    if project is None:
        raise NotFound(f"project {project_id} does not exist")
    if project.owner_id != user_id:
        raise Forbidden("project belongs to another user")
    return project


async def list_projects(db: AsyncSession, user_id: str) -> list[Project]:
    statement = (
        select(Project)
        .where(Project.owner_id == user_id)
        .order_by(Project.updated_at.desc())
    )
    return list((await db.execute(statement)).scalars().all())


async def update_project(
    db: AsyncSession,
    project: Project,
    *,
    name: str | None = None,
    description: str | None = None,
) -> Project:
    if name is not None and name.strip():
        project.name = name.strip()
    if description is not None:
        project.description = description
    project.updated_at = utcnow()
    await db.flush()
    await publish(
        db,
        project_id=project.id,
        event_type=EventType.PROJECT_UPDATED,
        payload={"name": project.name},
    )
    return project


async def transition_project(
    db: AsyncSession, project: Project, target: ProjectStatus, *, reason: str | None = None
) -> Project:
    if project.status == target.value:
        return project
    assert_project_transition(project.status, target)
    previous = project.status
    project.status = target.value
    project.updated_at = utcnow()
    await db.flush()
    await publish(
        db,
        project_id=project.id,
        event_type=EventType.PROJECT_STATUS_CHANGED,
        payload={"from": previous, "to": project.status, "reason": reason},
    )
    return project


async def delete_project(db: AsyncSession, project: Project) -> None:
    await db.delete(project)
    await db.flush()


async def archive_project(db: AsyncSession, project: Project) -> Project:
    return await transition_project(db, project, ProjectStatus.ARCHIVED, reason="user archived project")


async def start_planning(db: AsyncSession, project: Project) -> Project:
    if project.status == ProjectStatus.DRAFT.value:
        return await transition_project(db, project, ProjectStatus.PLANNING)
    if project.status == ProjectStatus.PLANNING.value:
        return project
    if project.status in {ProjectStatus.AWAITING_APPROVAL.value, ProjectStatus.FAILED.value}:
        return await transition_project(db, project, ProjectStatus.PLANNING)
    return project
