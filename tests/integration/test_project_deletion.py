"""Integration tests for full project deletion (database + workspace + artifacts on disk)."""

from __future__ import annotations

from fastapi import FastAPI
from httpx import AsyncClient
from reforge_api.db import get_session_factory
from reforge_api.domain.artifacts import put_artifact
from reforge_api.domain.models import Project
from reforge_api.execution.workspaces import create_workspace
from reforge_api.settings import get_settings

from tests.support import create_project, signup


async def test_delete_project_removes_db_workspaces_and_artifacts_from_disk(
    client: AsyncClient,
    app: FastAPI,
) -> None:
    await signup(client, "cleanup-owner@example.com")
    doomed = await create_project(client, "Doomed App")
    survivor = await create_project(client, "Survivor App")
    doomed_id = doomed["id"]
    survivor_id = survivor["id"]

    settings = get_settings()
    factory = app.dependency_overrides[get_session_factory]()
    async with factory() as db:
        doomed_row = await db.get(Project, doomed_id)
        survivor_row = await db.get(Project, survivor_id)
        assert doomed_row is not None
        assert survivor_row is not None

        doomed_ws = await create_workspace(db, doomed_row, build_id="bld_doomed")
        survivor_ws = await create_workspace(db, survivor_row, build_id="bld_survivor")
        doomed_art = await put_artifact(
            db,
            project_id=doomed_id,
            kind="build-manifest",
            data={"ok": True},
            build_id="bld_doomed",
        )
        survivor_art = await put_artifact(
            db,
            project_id=survivor_id,
            kind="build-manifest",
            data={"ok": True},
            build_id="bld_survivor",
        )
        await db.commit()

    doomed_ws_dir = settings.workspace_dir / doomed_id
    survivor_ws_dir = settings.workspace_dir / survivor_id
    doomed_obj_dir = settings.data_dir / "objects" / doomed_id
    survivor_obj_dir = settings.data_dir / "objects" / survivor_id

    assert doomed_ws.path
    assert survivor_ws.path
    assert doomed_art.storage_location
    assert survivor_art.storage_location
    assert doomed_ws_dir.exists()
    assert doomed_obj_dir.exists()
    assert survivor_ws_dir.exists()
    assert survivor_obj_dir.exists()

    deleted = await client.delete(f"/api/projects/{doomed_id}")
    assert deleted.status_code == 200
    assert deleted.json()["message"] == "project deleted"

    # Project and its disk directories are completely gone
    assert (await client.get(f"/api/projects/{doomed_id}")).status_code == 404
    assert not doomed_ws_dir.exists()
    assert not doomed_obj_dir.exists()

    # Other projects and their disk directories remain untouched
    assert (await client.get(f"/api/projects/{survivor_id}")).status_code == 200
    assert survivor_ws_dir.exists()
    assert survivor_obj_dir.exists()
