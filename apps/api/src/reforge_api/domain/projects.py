"""Project lifecycle and ownership (docs 5.2, 17.1)."""

from __future__ import annotations

import asyncio
import shutil
from pathlib import Path
from typing import Any

from reforge_observability import get_logger
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from reforge_api.domain.enums import ProjectStatus
from reforge_api.domain.models import (
    Artifact,
    Project,
    ProviderCredential,
    Workspace,
)
from reforge_api.domain.state_machine import assert_project_transition
from reforge_api.events.bus import publish
from reforge_api.events.types import EventType
from reforge_api.providers.storage import get_artifact_store
from reforge_api.settings import get_settings
from reforge_api.shared.errors import Forbidden, NotFound
from reforge_api.shared.ids import new_id
from reforge_api.shared.time import utcnow

log = get_logger(__name__)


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


def _cleanup_project_files(
    *,
    project_id: str,
    workspace_dir: Path,
    data_dir: Path,
    workspace_paths: list[str],
    artifact_locations: list[str],
) -> int:
    workspace_root = workspace_dir.resolve()
    candidate_dirs: set[Path] = set()
    project_ws_dir = (workspace_root / project_id).resolve()
    if project_ws_dir != workspace_root and project_ws_dir.is_relative_to(workspace_root):
        candidate_dirs.add(project_ws_dir)
    for raw_path in workspace_paths:
        try:
            resolved = Path(raw_path).resolve()
        except OSError:
            continue
        if resolved != workspace_root and resolved.is_relative_to(workspace_root):
            candidate_dirs.add(resolved)

    removed_workspaces = 0
    for target in candidate_dirs:
        if target.exists():
            shutil.rmtree(target, ignore_errors=True)
            removed_workspaces += 1

    data_root = data_dir.resolve()
    for location in artifact_locations:
        if location.startswith("s3://"):
            continue
        try:
            file_path = Path(location).resolve()
        except OSError:
            continue
        if file_path.is_file() and file_path.is_relative_to(data_root):
            file_path.unlink(missing_ok=True)
    return removed_workspaces


async def delete_project(db: AsyncSession, project: Project) -> None:
    project_id = project.id
    settings = get_settings()

    workspace_paths = list(
        (
            await db.execute(select(Workspace.path).where(Workspace.project_id == project_id))
        ).scalars()
    )
    artifact_locations = list(
        (
            await db.execute(
                select(Artifact.storage_location).where(Artifact.project_id == project_id)
            )
        ).scalars()
    )

    await db.execute(
        delete(ProviderCredential).where(ProviderCredential.project_id == project_id)
    )
    await db.delete(project)
    await db.flush()

    removed_workspaces = await asyncio.to_thread(
        _cleanup_project_files,
        project_id=project_id,
        workspace_dir=settings.workspace_dir,
        data_dir=settings.data_dir,
        workspace_paths=workspace_paths,
        artifact_locations=artifact_locations,
    )
    removed_artifacts = await get_artifact_store().delete_prefix(project_id)

    log.info(
        "project_deleted",
        project_id=project_id,
        removed_workspaces=removed_workspaces,
        removed_artifacts=removed_artifacts,
    )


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
