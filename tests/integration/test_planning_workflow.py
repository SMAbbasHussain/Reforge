"""Phase 2 gate: idea to approved blueprint, build blocked until approval."""

from __future__ import annotations

from httpx import AsyncClient

from tests.support import (
    MESSENGER_IDEA,
    approve_blueprint,
    blueprint_document,
    create_project,
    plan_project,
    signup,
)


async def test_planning_produces_a_versioned_blueprint(client: AsyncClient, settings_env):
    await signup(client)
    project = await create_project(client)
    result = await plan_project(client, project["id"], MESSENGER_IDEA)

    assert result["status"] == "completed"
    assert result["blueprint_version_id"]
    assert result["version"] == 1
    assert {"authentication", "messaging", "file-management"} <= set(result["modules"])
    assert result["requirements"] >= 2

    detail = await client.get(f"/api/projects/{project['id']}")
    assert detail.json()["status"] == "awaiting_approval"

    versions = await client.get(f"/api/projects/{project['id']}/blueprints")
    assert len(versions.json()) == 1
    document = versions.json()[0]["document"]
    assert document["project"]["name"]
    assert document["architecture"]["stack"]["language"] == "typescript"

    # Planning Mode is research only: no workspace or clone artifacts were created.
    workspace_files = list(settings_env.workspace_dir.rglob("*"))
    assert workspace_files == []


async def test_build_mode_requires_a_granted_approval(client: AsyncClient):
    await signup(client)
    project = await create_project(client)
    planned = await plan_project(client, project["id"])

    blocked = await client.post(f"/api/projects/{project['id']}/builds", json={"auto_start": False})
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "approval_required"

    await approve_blueprint(client, planned["blueprint_version_id"])
    allowed = await client.post(f"/api/projects/{project['id']}/builds", json={"auto_start": False})
    assert allowed.status_code == 201
    assert allowed.json()["status"] == "pending"


async def test_rejection_keeps_the_build_blocked(client: AsyncClient):
    await signup(client)
    project = await create_project(client)
    planned = await plan_project(client, project["id"])

    rejected = await client.post(
        f"/api/blueprints/{planned['blueprint_version_id']}/approve",
        json={"decision": "rejected", "comment": "not yet"},
    )
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "rejected"

    blocked = await client.post(f"/api/projects/{project['id']}/builds", json={"auto_start": False})
    assert blocked.status_code == 409


async def test_material_edit_creates_a_new_version_and_needs_new_approval(client: AsyncClient):
    await signup(client)
    project = await create_project(client)
    planned = await plan_project(client, project["id"])
    await approve_blueprint(client, planned["blueprint_version_id"])

    edited_document = blueprint_document(name="Messenger v2")
    edited_document["modules"] = [
        *edited_document["modules"],
        {
            "id": "billing",
            "name": "Billing",
            "purpose": "Subscriptions",
            "responsibilities": ["Subscriptions"],
            "provides": ["BillingService"],
            "requires": [],
            "composition_strategy": "extract",
            "package_dependencies": [],
        },
    ]
    edited = await client.patch(
        f"/api/blueprints/{planned['blueprint_version_id']}", json={"document": edited_document}
    )
    assert edited.status_code == 201, edited.text
    body = edited.json()
    assert body["version"] == 2
    assert body["is_material"] is True
    assert "modules" in body["change_summary"]["changed_sections"]

    blocked = await client.post(f"/api/projects/{project['id']}/builds", json={"auto_start": False})
    assert blocked.status_code == 409
    assert "not been approved" in blocked.json()["error"]["message"]


async def test_old_blueprint_version_cannot_be_approved(client: AsyncClient):
    await signup(client)
    project = await create_project(client)
    planned = await plan_project(client, project["id"])
    await client.patch(
        f"/api/blueprints/{planned['blueprint_version_id']}",
        json={"document": blueprint_document(name="v2")},
    )
    stale = await client.post(
        f"/api/blueprints/{planned['blueprint_version_id']}/approve", json={"decision": "granted"}
    )
    assert stale.status_code == 409


async def test_invalid_blueprint_is_rejected_with_errors(client: AsyncClient):
    await signup(client)
    project = await create_project(client)
    planned = await plan_project(client, project["id"])

    invalid = blueprint_document(
        dependencies=[
            {"source_module_id": "authentication", "target_module_id": "messaging"},
            {"source_module_id": "messaging", "target_module_id": "authentication"},
        ]
    )
    response = await client.patch(
        f"/api/blueprints/{planned['blueprint_version_id']}", json={"document": invalid}
    )
    assert response.status_code == 422
    assert response.json()["error"]["details"]["errors"]


async def test_approval_records_are_immutable(client: AsyncClient):
    await signup(client)
    project = await create_project(client)
    planned = await plan_project(client, project["id"])
    approval = await approve_blueprint(client, planned["blueprint_version_id"])

    second = await client.post(
        f"/api/approvals/{approval['id']}/decision", json={"decision": "rejected"}
    )
    assert second.status_code == 409
    assert second.json()["error"]["code"] == "conflict"
