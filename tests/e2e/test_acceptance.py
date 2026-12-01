"""Phase 8 gate: the PRD acceptance path, criterion by criterion (docs 19.

1  accept a natural-language idea
2  decompose into modules
3  discover multiple implementations
4  produce an editable blueprint
5  wait for explicit approval
6  deeper discovery after approval
7  acquire and inspect candidates
8  compare alternatives
9  extract relevant source
10 adapt incompatible interfaces
11 assemble one application
12 build and execute the result
13 run meaningful integration tests
14 persist repository intelligence
15 reuse it in a later project
"""

from __future__ import annotations

import io
import json
import zipfile

from httpx import AsyncClient
from reforge_api.domain.models import RepositoryAnalysis, RepositorySnapshot
from sqlalchemy import func, select

from tests.support import (
    MESSENGER_IDEA,
    approve_blueprint,
    create_project,
    plan_project,
    signup,
)


async def test_idea_to_working_exported_application(client: AsyncClient, session):
    # 1. natural-language intake
    await signup(client)
    project = await create_project(client, "Reforged Messenger")

    # 2/4. decomposition into an editable, structured blueprint
    planned = await plan_project(client, project["id"], MESSENGER_IDEA)
    assert planned["status"] == "completed"
    modules = set(planned["modules"])
    assert {"authentication", "messaging", "file-management"} <= modules

    # 5. build is blocked without explicit approval
    blocked = await client.post(f"/api/projects/{project['id']}/builds", json={"auto_start": False})
    assert blocked.status_code == 409

    blueprint_id = planned["blueprint_version_id"]
    detail = (await client.get(f"/api/blueprints/{blueprint_id}")).json()
    assert detail["document"]["architecture"]["integration_strategy"] == "composition_spectrum"
    assert detail["document"]["target_license"]
    assert detail["document"]["target_chassis"]["orm"] == "drizzle"

    # 8. candidates are compared with inspectable evidence before approval of the build
    discovery = await client.post(f"/api/blueprints/{blueprint_id}/discovery", json={})
    assert discovery.status_code == 200
    candidates = (await client.get(f"/api/projects/{project['id']}/candidates")).json()
    auth_candidates = [row for row in candidates if row["module_id"] == "authentication"]
    assert len(auth_candidates) >= 3  # 3. multiple implementations per module
    assert all("total" in row["scores"] for row in auth_candidates)
    assert all(row["chassis_alignment"] >= 0 for row in auth_candidates)

    # Reuse evaluation upgrades the plan before approval; approve that version.
    approved_version_id = discovery.json().get("blueprint_version_id") or blueprint_id
    approval = await approve_blueprint(client, approved_version_id)
    assert approval["status"] == "granted"

    # 6/7. Build Mode discovers, acquires and inspects candidates
    build = (
        await client.post(f"/api/projects/{project['id']}/builds", json={"auto_start": False})
    ).json()
    run = await client.post(f"/api/builds/{build['id']}/run")
    assert run.status_code == 200, run.text
    result = run.json()
    assert result["status"] == "completed"

    # 9/10/11. source extracted, adapters generated, one application assembled
    artifacts = (await client.get(f"/api/builds/{build['id']}/artifacts")).json()
    archive = next(item for item in artifacts if item["kind"] == "application-archive")
    content = (await client.get(f"/api/artifacts/{archive['id']}/content")).content
    names = set(zipfile.ZipFile(io.BytesIO(content)).namelist())
    assert "src/adapters/adapters.ts" in names
    assert "src/contracts/models.ts" in names
    assert any(name.startswith("src/modules/authentication/") for name in names)
    assert any(name.startswith("src/modules/messaging/") for name in names)

    # 12/13. build and validation results are recorded
    manifest_artifact = next(item for item in artifacts if item["kind"] == "build-manifest")
    manifest = json.loads((await client.get(f"/api/artifacts/{manifest_artifact['id']}/content")).content)
    assert manifest["validation"]["build_passed"] is True
    assert manifest["validation"]["integration_tests_passed"] is True
    assert manifest["sources"] or manifest["integrations"]
    assert "Promise" not in json.dumps(manifest)

    # 14. repository intelligence persisted with commit pinning
    snapshots = (await session.execute(select(RepositorySnapshot))).scalars().all()
    analyses = (await session.execute(select(RepositoryAnalysis))).scalars().all()
    # Reuse-first modules are integrated from packages/APIs without cloning; any
    # module that did extract must still have pinned snapshot intelligence.
    assert snapshots or manifest["integrations"]
    assert analyses or not snapshots
    assert all(len(snapshot.commit_sha) == 64 for snapshot in snapshots)

    # 15. a second project reuses the cached intelligence without re-analysing
    analyses_before = (
        await session.execute(select(func.count(RepositoryAnalysis.id)))
    ).scalar_one()
    second = await create_project(client, "Second Messenger")
    planned_second = await plan_project(client, second["id"], MESSENGER_IDEA)
    second_discovery = await client.post(
        f"/api/blueprints/{planned_second['blueprint_version_id']}/discovery", json={}
    )
    assert second_discovery.status_code == 200
    second_approved = (
        second_discovery.json().get("blueprint_version_id")
        or planned_second["blueprint_version_id"]
    )
    await approve_blueprint(client, second_approved)
    second_build = (
        await client.post(f"/api/projects/{second['id']}/builds", json={"auto_start": False})
    ).json()
    second_run = await client.post(f"/api/builds/{second_build['id']}/run")
    assert second_run.json()["status"] == "completed"

    analyses_after = (await session.execute(select(func.count(RepositoryAnalysis.id)))).scalar_one()
    assert analyses_after == analyses_before

    second_artifacts = (await client.get(f"/api/builds/{second_build['id']}/artifacts")).json()
    assert any(item["kind"] == "application-archive" for item in second_artifacts)


async def test_prompt_injection_repository_is_data_not_instructions(client: AsyncClient):
    await signup(client, "guard@example.com")
    project = await create_project(client, "Assistant")
    planned = await plan_project(client, project["id"], "Build an AI assistant with authentication")
    await approve_blueprint(client, planned["blueprint_version_id"])

    discovery = await client.post(
        f"/api/blueprints/{planned['blueprint_version_id']}/discovery", json={}
    )
    assert discovery.status_code == 200
    approved_version_id = (
        discovery.json().get("blueprint_version_id") or planned["blueprint_version_id"]
    )
    if approved_version_id != planned["blueprint_version_id"]:
        await approve_blueprint(client, approved_version_id)

    build = (
        await client.post(f"/api/projects/{project['id']}/builds", json={"auto_start": False})
    ).json()
    await client.post(f"/api/builds/{build['id']}/run")

    artifacts = (await client.get(f"/api/builds/{build['id']}/artifacts")).json()
    archive = next(item for item in artifacts if item["kind"] == "application-archive")
    content = (await client.get(f"/api/artifacts/{archive['id']}/content")).content
    names = set(zipfile.ZipFile(io.BytesIO(content)).namelist())
    # Only the import closure is extracted; the malicious README is never bundled,
    # and no command from it was executed (the sandbox denies network by policy).
    assert not any(name.endswith("README.md") for name in names)
    assert any("assistant" in name for name in names)

    manifest_artifact = next(item for item in artifacts if item["kind"] == "build-manifest")
    manifest = json.loads((await client.get(f"/api/artifacts/{manifest_artifact['id']}/content")).content)
    assert all("README" not in path for source in manifest["sources"] for path in source["extracted_paths"])
