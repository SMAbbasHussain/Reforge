"""Phase 7 gate: sandboxed build, durable stages, manifest, control operations."""

from __future__ import annotations

import io
import json
import zipfile

from httpx import AsyncClient
from reforge_api.domain.enums import STAGE_ORDER, BuildStatus
from reforge_api.domain.models import Build, Project, RepositorySnapshot
from reforge_api.execution.sandbox import FakeSandbox, SandboxResult, get_sandbox
from reforge_api.providers.llm import get_llm_provider
from reforge_api.workflows.build import run_build
from sqlalchemy import select

from tests.support import (
    MESSENGER_IDEA,
    NOTIFICATION_IDEA,
    approve_blueprint,
    create_project,
    plan_project,
    signup,
)


async def prepared(client: AsyncClient, idea: str = MESSENGER_IDEA) -> tuple[dict, dict]:
    await signup(client)
    project = await create_project(client)
    planned = await plan_project(client, project["id"], idea)
    await approve_blueprint(client, planned["blueprint_version_id"])
    return project, planned


async def start(client: AsyncClient, project_id: str) -> dict:
    response = await client.post(f"/api/projects/{project_id}/builds", json={"auto_start": False})
    assert response.status_code == 201, response.text
    return response.json()


async def test_full_build_completes_and_packages_artifacts(client: AsyncClient):
    project, _ = await prepared(client)
    build = await start(client, project["id"])

    run = await client.post(f"/api/builds/{build['id']}/run")
    assert run.status_code == 200, run.text
    result = run.json()
    assert result["status"] == BuildStatus.COMPLETED.value
    assert result["failure_summary"] is None

    for stage in STAGE_ORDER:
        assert result["stages"][stage.value]["status"] == BuildStatus.COMPLETED.value, stage.value

    detail = await client.get(f"/api/projects/{project['id']}")
    assert detail.json()["status"] == "completed"

    artifacts = await client.get(f"/api/builds/{build['id']}/artifacts")
    kinds = {artifact["kind"] for artifact in artifacts.json()}
    assert {"build-manifest", "application-archive", "candidate-selection"} <= kinds

    archive = next(a for a in artifacts.json() if a["kind"] == "application-archive")
    download = await client.get(f"/api/artifacts/{archive['id']}/content")
    assert download.status_code == 200
    names = set(zipfile.ZipFile(io.BytesIO(download.content)).namelist())
    assert "BUILD_MANIFEST.json" in names
    assert "THIRD_PARTY_NOTICES.md" in names
    assert "src/contracts/models.ts" in names
    assert "src/adapters/adapters.mjs" in names
    assert "src/modules/authentication/src/index.ts" in names
    assert "src/modules/messaging/src/index.ts" in names
    assert "provenance/dependencies.json" in names

    manifest_artifact = next(a for a in artifacts.json() if a["kind"] == "build-manifest")
    manifest_response = await client.get(f"/api/artifacts/{manifest_artifact['id']}/content")
    manifest = json.loads(manifest_response.content)
    assert manifest["build_id"] == build["id"]
    assert manifest["sources"]
    assert all(len(source["commit_sha"]) == 64 for source in manifest["sources"])
    assert manifest["validation"]["build_passed"] is True
    assert manifest["files"]

    notices = zipfile.ZipFile(io.BytesIO(download.content)).read("THIRD_PARTY_NOTICES.md").decode()
    assert "fixtures/auth-module" in notices
    assert "MIT" in notices


async def test_manifest_is_traceable_to_pinned_snapshots(client: AsyncClient, session):
    project, _ = await prepared(client)
    build = await start(client, project["id"])
    await client.post(f"/api/builds/{build['id']}/run")

    artifacts = (await client.get(f"/api/builds/{build['id']}/artifacts")).json()
    manifest_artifact = next(a for a in artifacts if a["kind"] == "build-manifest")
    manifest = json.loads((await client.get(f"/api/artifacts/{manifest_artifact['id']}/content")).content)

    snapshots = (await session.execute(select(RepositorySnapshot))).scalars().all()
    pinned = {snapshot.commit_sha for snapshot in snapshots}
    assert pinned
    for source in manifest["sources"]:
        assert source["commit_sha"] in pinned


async def test_build_pause_and_resume(client: AsyncClient, session):
    project, _ = await prepared(client)
    build_row = await start(client, project["id"])

    row = await session.get(Build, build_row["id"])
    row.pause_requested = True
    await session.commit()

    paused = await client.post(f"/api/builds/{build_row['id']}/run")
    assert paused.json()["status"] == BuildStatus.PAUSED.value

    await session.refresh(row)
    row.pause_requested = False
    await session.commit()

    resumed = await client.post(f"/api/builds/{build_row['id']}/run")
    assert resumed.json()["status"] == BuildStatus.COMPLETED.value


async def test_build_cancel_is_recorded(client: AsyncClient, session):
    project, _ = await prepared(client)
    build_row = await start(client, project["id"])

    row = await session.get(Build, build_row["id"])
    row.cancel_requested = True
    await session.commit()

    cancelled = await client.post(f"/api/builds/{build_row['id']}/run")
    assert cancelled.json()["status"] == BuildStatus.CANCELLED.value
    detail = await client.get(f"/api/projects/{project['id']}")
    assert detail.json()["status"] == "cancelled"


async def test_cancel_paused_build_finishes_without_a_worker(client: AsyncClient, session):
    project, _ = await prepared(client)
    build_row = await start(client, project["id"])
    row = await session.get(Build, build_row["id"])
    row.pause_requested = True
    await session.commit()
    paused = await client.post(f"/api/builds/{row.id}/run")
    assert paused.json()["status"] == BuildStatus.PAUSED.value

    cancelled = await client.post(f"/api/builds/{row.id}/cancel")
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == BuildStatus.CANCELLED.value
    assert cancelled.json()["completed_at"] is not None
    assert cancelled.json()["failure_summary"] == "cancelled while paused"
    assert (await client.get(f"/api/projects/{project['id']}")).json()["status"] == "cancelled"
    # The inactive build no longer blocks another build of the approved plan.
    replacement = await start(client, project["id"])
    assert replacement["id"] != row.id
    assert replacement["status"] == BuildStatus.PENDING.value


async def test_validation_failure_retries_are_bounded(client: AsyncClient, session):
    project, _ = await prepared(client)
    sandbox = get_sandbox()
    assert isinstance(sandbox, FakeSandbox)
    sandbox.on(
        "run typecheck",
        SandboxResult(command=[], exit_code=2, stderr="error TS1005: expected ')'"),
    )
    build_row = await start(client, project["id"])
    response = await client.post(f"/api/builds/{build_row['id']}/run")
    result = response.json()
    assert result["status"] == BuildStatus.FAILED.value
    assert "validation failed" in (result["failure_summary"] or "")
    assert result["repair_attempts"] == 1
    assert result["stages"]["unit_validation"]["attempts"] == 2

    detail = await client.get(f"/api/projects/{project['id']}")
    assert detail.json()["status"] == "failed"


async def test_unlicensed_candidate_blocks_build_until_approval(client: AsyncClient):
    await signup(client)
    project = await create_project(client)
    planned = await plan_project(client, project["id"], NOTIFICATION_IDEA)
    await approve_blueprint(client, planned["blueprint_version_id"])
    build_row = await start(client, project["id"])

    blocked = await client.post(f"/api/builds/{build_row['id']}/run")
    assert blocked.json()["status"] == BuildStatus.PAUSED.value
    assert "license approval required" in (blocked.json()["failure_summary"] or "")

    approvals = (await client.get(f"/api/projects/{project['id']}/approvals")).json()
    pending = [
        approval
        for approval in approvals
        if approval["approval_type"] == "license_exception" and approval["status"] == "pending"
    ]
    assert pending
    granted = await client.post(
        f"/api/approvals/{pending[0]['id']}/decision",
        json={"decision": "granted", "comment": "fixture license accepted for the demo"},
    )
    assert granted.status_code == 200

    resumed = await client.post(f"/api/builds/{build_row['id']}/run")
    assert resumed.json()["status"] == BuildStatus.COMPLETED.value

    artifacts = (await client.get(f"/api/builds/{build_row['id']}/artifacts")).json()
    manifest_artifact = next(a for a in artifacts if a["kind"] == "build-manifest")
    manifest = json.loads((await client.get(f"/api/artifacts/{manifest_artifact['id']}/content")).content)
    repositories = {source["repository"] for source in manifest["sources"]}
    assert "https://example.invalid/fixtures/no-license-module" in repositories


async def test_build_requires_authenticated_ownership(client: AsyncClient, second_client: AsyncClient):
    project, _ = await prepared(client)
    build_row = await start(client, project["id"])

    await signup(second_client, "other@example.com")
    forbidden = await second_client.get(f"/api/builds/{build_row['id']}")
    assert forbidden.status_code == 403


async def test_run_build_service_is_idempotent_for_analyses(client: AsyncClient, session):
    project, _ = await prepared(client)
    build_row = await start(client, project["id"])
    row = await session.get(Build, build_row["id"])
    await run_build(session, row.id, llm=get_llm_provider())
    await session.commit()

    first_count = len(
        (await session.execute(select(RepositorySnapshot))).scalars().all()
    )
    assert first_count >= 1

    with __import__("pytest").raises(Exception):
        await run_build(session, row.id, llm=get_llm_provider())


async def test_project_completion_requires_all_validation(client: AsyncClient, session):
    project, _ = await prepared(client)
    build_row = await start(client, project["id"])
    await client.post(f"/api/builds/{build_row['id']}/run")

    row = await session.get(Project, project["id"])
    assert row.status == "completed"


async def test_build_records_and_preserves_stage_plan_and_pipeline_version(client: AsyncClient):
    project, _ = await prepared(client)
    created = await start(client, project["id"])
    expected_plan = [stage.value for stage in STAGE_ORDER]

    assert created["metrics"]["pipeline_version"] == "2.1"
    assert created["metrics"]["stage_plan"] == expected_plan
    assert created["pause_requested"] is False
    assert created["cancel_requested"] is False

    run = await client.post(f"/api/builds/{created['id']}/run")
    assert run.status_code == 200
    completed = run.json()
    assert completed["status"] == BuildStatus.COMPLETED.value
    assert completed["metrics"]["pipeline_version"] == "2.1"
    assert completed["metrics"]["stage_plan"] == expected_plan
    assert completed["pause_requested"] is False
    assert completed["cancel_requested"] is False


async def test_build_pause_and_cancel_flags_reflect_pending_and_settled_states(
    client: AsyncClient, session
):
    project, _ = await prepared(client)
    created = await start(client, project["id"])

    # Simulate an active running build so pause_requested can be requested via API.
    row = await session.get(Build, created["id"])
    assert row is not None
    row.status = BuildStatus.RUNNING.value
    await session.commit()

    paused_req = await client.post(f"/api/builds/{created['id']}/pause")
    assert paused_req.status_code == 200
    assert paused_req.json()["status"] == BuildStatus.RUNNING.value
    assert paused_req.json()["pause_requested"] is True
    assert paused_req.json()["cancel_requested"] is False

    # Running at a boundary pauses cleanly and clears pause_requested.
    row = await session.get(Build, created["id"])
    assert row is not None
    row.status = BuildStatus.PENDING.value
    await session.commit()
    resumed_pause_boundary = await client.post(f"/api/builds/{created['id']}/run")
    assert resumed_pause_boundary.status_code == 200
    assert resumed_pause_boundary.json()["status"] == BuildStatus.PAUSED.value
    assert resumed_pause_boundary.json()["pause_requested"] is False

    # Immediate cancel while paused clears both flags and sets cancelled.
    cancelled = await client.post(f"/api/builds/{created['id']}/cancel")
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == BuildStatus.CANCELLED.value
    assert cancelled.json()["cancel_requested"] is False
    assert cancelled.json()["pause_requested"] is False

    # Running build cancel sets cancel_requested=True until the boundary completes cancellation.
    second = await start(client, project["id"])
    second_row = await session.get(Build, second["id"])
    assert second_row is not None
    second_row.status = BuildStatus.RUNNING.value
    await session.commit()

    cancel_req = await client.post(f"/api/builds/{second['id']}/cancel")
    assert cancel_req.status_code == 200
    assert cancel_req.json()["status"] == BuildStatus.RUNNING.value
    assert cancel_req.json()["cancel_requested"] is True

    second_row = await session.get(Build, second["id"])
    assert second_row is not None
    second_row.status = BuildStatus.PENDING.value
    await session.commit()
    settled = await client.post(f"/api/builds/{second['id']}/run")
    assert settled.status_code == 200
    assert settled.json()["status"] == BuildStatus.CANCELLED.value
    assert settled.json()["cancel_requested"] is False
    assert settled.json()["pause_requested"] is False
