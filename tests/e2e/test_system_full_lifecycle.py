"""System-level end-to-end test covering the entire Reforge HTTP API surface."""

from __future__ import annotations

import io
import json
import zipfile

from httpx import AsyncClient

from tests.conftest import signup


async def test_full_system_lifecycle_auth_planning_discovery_build_export_and_sse(
    client: AsyncClient, second_client: AsyncClient
) -> None:
    # 1. Unauthenticated access must be rejected with 401
    unauth = await client.get("/api/projects")
    assert unauth.status_code == 401

    # 2. Register two independent users
    user_a = await signup(client, email="owner@example.com", password="strong-password-1")
    assert user_a["email"] == "owner@example.com"
    await signup(second_client, email="other@example.com", password="strong-password-2")

    # 3. Create project with explicit target license
    created = await client.post(
        "/api/projects",
        json={
            "name": "System E2E Messenger",
            "description": "Messaging app with authentication and direct messages",
            "target_license": "MIT",
        },
    )
    assert created.status_code == 201, created.text
    project = created.json()
    project_id = project["id"]
    assert project["target_license"] == "MIT"

    # 4. Cross-user tenant isolation must return 403
    forbidden = await second_client.get(f"/api/projects/{project_id}")
    assert forbidden.status_code == 403

    # 5. Start Planning Mode (research-only)
    plan_res = await client.post(
        f"/api/projects/{project_id}/planning/start",
        json={
            "idea": "Build a TypeScript messaging app with authentication and direct messages",
            "constraints": {"target_license": "MIT"},
        },
    )
    assert plan_res.status_code == 200, plan_res.text
    plan = plan_res.json()
    assert plan["status"] == "completed"
    v1_id = plan["blueprint_version_id"]
    assert v1_id is not None
    assert "authentication" in plan["modules"]
    assert "messaging" in plan["modules"]

    # 6. Build before approval must be blocked with 409
    blocked_build = await client.post(
        f"/api/projects/{project_id}/builds",
        json={"auto_start": False},
    )
    assert blocked_build.status_code == 409

    # 7. Approve v1, then make a material edit -> v2 invalidates v1 approval!
    approve_v1 = await client.post(
        f"/api/blueprints/{v1_id}/approve",
        json={"decision": "granted", "comment": "Initial approval"},
    )
    assert approve_v1.status_code == 200

    v1_doc = (await client.get(f"/api/blueprints/{v1_id}")).json()["document"]
    v1_doc["modules"].append(
        {
            "id": "audit-log",
            "name": "Audit Log",
            "purpose": "Record audit events",
            "responsibilities": ["Audit"],
            "provides": ["AuditService"],
            "requires": [],
            "composition_strategy": "generate",
            "package_dependencies": [],
        }
    )
    edit_res = await client.patch(
        f"/api/blueprints/{v1_id}",
        json={"document": v1_doc, "created_by": "user"},
    )
    assert edit_res.status_code == 201, edit_res.text
    v2 = edit_res.json()
    v2_id = v2["id"]
    assert v2["version"] == 2
    assert v2["is_material"] is True

    # Stale approval check: build must be refused until v2 is approved
    stale_build = await client.post(
        f"/api/projects/{project_id}/builds",
        json={"auto_start": False},
    )
    assert stale_build.status_code == 409

    # 8. Run Discovery Funnel on v2 and inspect candidates
    disc_res = await client.post(f"/api/blueprints/{v2_id}/discovery", json={})
    assert disc_res.status_code == 200, disc_res.text
    candidates = (await client.get(f"/api/projects/{project_id}/candidates")).json()
    assert len(candidates) >= 1
    assert all("chassis_alignment" in c for c in candidates)

    # 9. Approve the reuse-upgraded version (discovery runs before approval and
    # creates a new version when it changes strategies or integration contracts).
    approved_id = disc_res.json().get("blueprint_version_id") or v2_id
    approve_v2 = await client.post(
        f"/api/blueprints/{approved_id}/approve",
        json={"decision": "granted", "comment": "Approved reuse-first plan with audit-log"},
    )
    assert approve_v2.status_code == 200

    # 10. Create a pending build with idempotency key, verify deduplication, then cancel it
    b_cancel = await client.post(
        f"/api/projects/{project_id}/builds",
        json={"auto_start": False, "idempotency_key": "idem-cancel-1"},
    )
    assert b_cancel.status_code == 201
    b_dup = await client.post(
        f"/api/projects/{project_id}/builds",
        json={"auto_start": False, "idempotency_key": "idem-cancel-1"},
    )
    assert b_dup.status_code == 201
    assert b_dup.json()["id"] == b_cancel.json()["id"]

    cancelled = await client.post(f"/api/builds/{b_cancel.json()['id']}/cancel")
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"

    # Re-approve or create a fresh build (project transitioned to cancelled -> create a new project? No,
    # let's test the full completed build on a clean build after transitioning back via re-planning or
    # directly start a fresh project for the completed build path).
    # Actually let's verify a clean completed build on a second project owned by the same user!
    p2 = (
        await client.post(
            "/api/projects",
            json={
                "name": "System E2E Complete",
                "description": "Authentication and messaging app",
                "target_license": "MIT",
            },
        )
    ).json()
    p2_id = p2["id"]
    p2_plan = (
        await client.post(
            f"/api/projects/{p2_id}/planning/start",
            json={"idea": "Build a messaging app with authentication", "constraints": {"target_license": "MIT"}},
        )
    ).json()
    p2_v1 = p2_plan["blueprint_version_id"]
    assert (
        await client.post(f"/api/blueprints/{p2_v1}/approve", json={"decision": "granted"})
    ).status_code == 200

    b_create = await client.post(
        f"/api/projects/{p2_id}/builds",
        json={"auto_start": False, "idempotency_key": "idem-complete-1"},
    )
    assert b_create.status_code == 201
    build_id = b_create.json()["id"]

    b_run = await client.post(f"/api/builds/{build_id}/run")
    assert b_run.status_code == 200, b_run.text
    finished = b_run.json()
    assert finished["status"] == "completed"
    assert len(finished["stages"]) == 18

    # 11. Inspect build artifacts: manifest, review-report, product-verification, cleanup, listing, archive
    artifacts = (await client.get(f"/api/builds/{build_id}/artifacts")).json()
    by_kind = {item["kind"]: item for item in artifacts}
    assert "build-manifest" in by_kind
    assert "review-report" in by_kind
    assert "product-verification" in by_kind
    assert "codebase-cleanup" in by_kind
    assert "source-listing" in by_kind
    assert "application-archive" in by_kind

    pv_res = await client.get(f"/api/artifacts/{by_kind['product-verification']['id']}/content")
    assert pv_res.status_code == 200
    pv = pv_res.json()
    assert pv["satisfied"] is True
    assert pv["alignment_score"] >= 0.5

    review_res = await client.get(f"/api/artifacts/{by_kind['review-report']['id']}/content")
    assert review_res.status_code == 200
    review = review_res.json()
    assert review["verdict"] == "pass"
    assert review["attribution_complete"] is True
    assert review["architecture_conformant"] is True

    manifest_res = await client.get(f"/api/artifacts/{by_kind['build-manifest']['id']}/content")
    assert manifest_res.status_code == 200
    manifest = manifest_res.json()
    assert manifest["validation"]["build_passed"] is True
    assert "composition" in manifest

    archive_res = await client.get(f"/api/artifacts/{by_kind['application-archive']['id']}/content")
    assert archive_res.status_code == 200
    with zipfile.ZipFile(io.BytesIO(archive_res.content)) as zf:
        names = set(zf.namelist())
        assert "BUILD_MANIFEST.json" in names
        assert "THIRD_PARTY_NOTICES.md" in names
        assert "package.json" in names
        parsed_pkg = json.loads(zf.read("package.json").decode("utf-8"))
        assert "name" in parsed_pkg

    # 12. Events replay + Agent activity log + Hybrid retrieval search
    events = (await client.get(f"/api/projects/{p2_id}/events/replay")).json()
    event_types = {e["type"] for e in events}
    assert "planning.completed" in event_types
    assert "build.started" in event_types
    assert "build.completed" in event_types

    activity = (await client.get(f"/api/projects/{p2_id}/activity")).json()
    assert any(task["agent_type"] == "reviewer" for task in activity)

    search_res = await client.post(
        "/api/retrieval/search",
        json={"query": "authentication session", "limit": 5},
    )
    assert search_res.status_code == 200
    assert "hits" in search_res.json()

    # 13. Health & metrics endpoints
    assert (await client.get("/health/live")).status_code == 200
    assert (await client.get("/health/metrics")).status_code == 200
