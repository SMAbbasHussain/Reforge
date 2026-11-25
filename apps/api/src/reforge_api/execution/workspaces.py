"""Mutable build workspaces, separate from immutable snapshots (docs 19.4)."""

from __future__ import annotations

import shutil
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from reforge_api.domain.models import Project, Workspace
from reforge_api.execution.git_ops import checkpoint, init_repository, rollback
from reforge_api.security.policies import assert_operation_allowed
from reforge_api.settings import get_settings
from reforge_api.shared.errors import ReforgeError
from reforge_api.shared.ids import new_id


async def create_workspace(db: AsyncSession, project: Project, *, build_id: str | None = None) -> Workspace:
    assert_operation_allowed("mutate_workspace")
    settings = get_settings()
    root = (settings.workspace_dir / project.id / (build_id or "manual")).resolve()
    base = settings.workspace_dir.resolve()
    if not str(root).startswith(str(base)):
        raise ReforgeError("workspace path escapes the workspace root", code="unsafe_workspace")
    root.mkdir(parents=True, exist_ok=True)

    workspace = Workspace(
        id=new_id("wsp"),
        project_id=project.id,
        build_id=build_id,
        path=str(root),
        status="active",
    )
    db.add(workspace)
    await db.flush()
    await init_repository(root)
    return workspace


def resolve_workspace(workspace: Workspace) -> Path:
    settings = get_settings()
    path = Path(workspace.path).resolve()
    base = settings.workspace_dir.resolve()
    if not str(path).startswith(str(base)):
        raise ReforgeError("workspace path escapes the workspace root", code="unsafe_workspace")
    return path


async def workspace_checkpoint(workspace: Workspace, message: str) -> str:
    return await checkpoint(resolve_workspace(workspace), message)


async def workspace_rollback(workspace: Workspace, commit: str) -> None:
    await rollback(resolve_workspace(workspace), commit)


async def cleanup_workspace(workspace: Workspace, *, keep: bool = False) -> None:
    path = resolve_workspace(workspace)
    if not keep and path.exists():
        shutil.rmtree(path, ignore_errors=True)
    workspace.status = "cleaned" if not keep else workspace.status
