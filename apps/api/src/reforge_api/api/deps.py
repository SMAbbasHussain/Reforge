"""Request dependencies."""

from __future__ import annotations

from typing import Annotated, Any, cast

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from reforge_api.db import get_session
from reforge_api.domain.models import Approval, Artifact, BlueprintVersion, Build, Project, User
from reforge_api.domain.projects import get_project
from reforge_api.security.sessions import resolve_session
from reforge_api.settings import get_settings
from reforge_api.shared.errors import Forbidden, NotFound, Unauthorized

SessionDep = Annotated[AsyncSession, Depends(get_session)]


async def get_current_user(request: Request, db: SessionDep) -> User:
    settings = get_settings()
    token = request.cookies.get(settings.session_cookie_name, "")
    if not token:
        raise Unauthorized("authentication required")
    user = await resolve_session(db, token)
    if user is None:
        raise Unauthorized("session is invalid or expired")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


async def get_owned_project(project_id: str, db: SessionDep, user: CurrentUser) -> Project:
    return await get_project(db, project_id, user.id)


OwnedProject = Annotated[Project, Depends(get_owned_project)]


async def _owned(
    db: AsyncSession, user: User, model: Any, object_id: str, project_field: str = "project_id"
) -> tuple[Any, Project]:
    instance = await db.get(model, object_id)
    if instance is None:
        raise NotFound(f"{getattr(model, '__tablename__', model)} {object_id} does not exist")
    project_id = getattr(instance, project_field)
    project = await db.get(Project, project_id)
    if project is None or project.owner_id != user.id:
        raise Forbidden("resource belongs to another user")
    return instance, project


async def get_owned_build(build_id: str, db: SessionDep, user: CurrentUser) -> Build:
    build, _ = await _owned(db, user, Build, build_id)
    return cast("Build", build)


async def get_owned_artifact(artifact_id: str, db: SessionDep, user: CurrentUser) -> Artifact:
    artifact, _ = await _owned(db, user, Artifact, artifact_id)
    return cast("Artifact", artifact)


async def get_owned_approval(approval_id: str, db: SessionDep, user: CurrentUser) -> Approval:
    approval, _ = await _owned(db, user, Approval, approval_id)
    return cast("Approval", approval)


async def get_owned_blueprint(blueprint_id: str, db: SessionDep, user: CurrentUser) -> BlueprintVersion:
    version, _ = await _owned(db, user, BlueprintVersion, blueprint_id)
    return cast("BlueprintVersion", version)


OwnedBuild = Annotated[Build, Depends(get_owned_build)]
OwnedArtifact = Annotated[Artifact, Depends(get_owned_artifact)]
OwnedApproval = Annotated[Approval, Depends(get_owned_approval)]
OwnedBlueprint = Annotated[BlueprintVersion, Depends(get_owned_blueprint)]
