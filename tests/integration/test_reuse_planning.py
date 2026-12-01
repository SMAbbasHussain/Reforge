"""Reuse-first enforcement: integration contracts chosen before approval and built.

These tests fail on the previous advisory behaviour: discovery could recommend a
package/API surface while the approved blueprint still generated native code.
"""

from __future__ import annotations

import io
import json
import zipfile

from httpx import AsyncClient

from tests.support import create_project, signup

AUTH_IDEA = "Authentication login and session management"


async def _plan_with_repository(client: AsyncClient, project_id: str, url: str) -> dict:
    return await _plan_with_repositories(client, project_id, [url])


async def _plan_with_repositories(
    client: AsyncClient, project_id: str, urls: list[str]
) -> dict:
    response = await client.post(
        f"/api/projects/{project_id}/planning/start",
        json={"idea": AUTH_IDEA, "constraints": {}, "repository_urls": urls},
    )
    assert response.status_code == 200, response.text
    return response.json()


async def _blueprints(client: AsyncClient, project_id: str) -> list[dict]:
    response = await client.get(f"/api/projects/{project_id}/blueprints")
    assert response.status_code == 200, response.text
    return response.json()


async def _archive_files(client: AsyncClient, build_id: str) -> dict[str, bytes]:
    artifacts = (await client.get(f"/api/builds/{build_id}/artifacts")).json()
    archive = next(row for row in artifacts if row["kind"] == "application-archive")
    download = await client.get(f"/api/artifacts/{archive['id']}/content")
    assert download.status_code == 200
    with zipfile.ZipFile(io.BytesIO(download.content)) as handle:
        return {name: handle.read(name) for name in handle.namelist()}


async def _manifest(client: AsyncClient, build_id: str) -> dict:
    artifacts = (await client.get(f"/api/builds/{build_id}/artifacts")).json()
    artifact = next(row for row in artifacts if row["kind"] == "build-manifest")
    response = await client.get(f"/api/artifacts/{artifact['id']}/content")
    assert response.status_code == 200
    return json.loads(response.content)


async def _run_build_after_approval(
    client: AsyncClient, project_id: str, upgraded_blueprint_id: str
) -> dict:
    # The approval gate must still reject the upgraded plan until it is approved.
    blocked = await client.post(f"/api/projects/{project_id}/builds", json={"auto_start": False})
    assert blocked.status_code >= 400, blocked.text
    assert "approval" in blocked.text.lower()

    approved = await client.post(
        f"/api/blueprints/{upgraded_blueprint_id}/approve",
        json={"decision": "granted", "comment": "approved upgraded reuse plan"},
    )
    assert approved.status_code == 200, approved.text

    created = await client.post(f"/api/projects/{project_id}/builds", json={"auto_start": False})
    assert created.status_code == 201, created.text
    build = created.json()
    run = await client.post(f"/api/builds/{build['id']}/run")
    assert run.status_code == 200, run.text
    assert run.json()["status"] == "completed", run.json()
    return run.json()


async def _prepare(client: AsyncClient, url: str) -> tuple[dict, dict, dict]:
    await signup(client)
    project = await create_project(client)
    planned = await _plan_with_repository(client, project["id"], url)
    blueprints = await _blueprints(client, project["id"])
    original = next(row for row in blueprints if row["id"] == planned["blueprint_version_id"])
    return project, planned, original


async def test_installable_package_surface_becomes_package_integration_before_approval(
    client: AsyncClient,
):
    url = "https://example.invalid/fixtures/reuse-package-auth"
    project, planned, original = await _prepare(client, url)

    discovery = await client.post(
        f"/api/blueprints/{planned['blueprint_version_id']}/discovery",
        json={"repository_urls": [url]},
    )
    assert discovery.status_code == 200, discovery.text
    result = discovery.json()
    assert result["requires_approval"] is True
    assert result["blueprint_version_id"] != planned["blueprint_version_id"]

    plan = result["reuse_plans"]["authentication"]
    assert plan["mode"] in {"package", "sdk"}
    assert plan["strategy"] == "package"
    assert plan["dependency"]["name"] == "@reforge-fixtures/auth-sdk"

    versions = await _blueprints(client, project["id"])
    upgraded = next(row for row in versions if row["id"] == result["blueprint_version_id"])
    module = next(
        item for item in upgraded["document"]["modules"] if item["id"] == "authentication"
    )
    assert module["composition_strategy"] == "package"
    assert "@reforge-fixtures/auth-sdk" in module["package_dependencies"]
    assert module["integration"]["mode"] in {"package", "sdk"}
    assert module["integration"]["repository_url"] == url
    assert module["integration"]["attribution_required"] is True
    assert original["document"]["modules"][0].get("integration") is None

    build = await _run_build_after_approval(client, project["id"], upgraded["id"])

    manifest = await _manifest(client, build["id"])
    assert manifest["module_composition"]["authentication"] == "package"
    integration = next(
        row for row in manifest["integrations"] if row["module_id"] == "authentication"
    )
    assert integration["mode"] in {"package", "sdk"}
    assert integration["dependency"]["name"] == "@reforge-fixtures/auth-sdk"

    files = await _archive_files(client, build["id"])
    package_json = json.loads(files["package.json"])
    assert package_json["dependencies"]["@reforge-fixtures/auth-sdk"]
    adapter = files["src/modules/authentication/index.ts"].decode()
    assert "@reforge-fixtures/auth-sdk" in adapter
    assert "import(upstreamModuleId)" in adapter
    assert "provenance/integrations/authentication.json" in files
    notices = files["THIRD_PARTY_NOTICES.md"].decode()
    assert url in notices
    assert not any(name.startswith("src/modules/authentication/src/") for name in files)


async def test_package_surface_outranks_source_only_candidate(client: AsyncClient):
    package_url = "https://example.invalid/fixtures/reuse-package-auth"
    source_url = "https://example.invalid/fixtures/reuse-source-auth"
    await signup(client)
    project = await create_project(client)
    planned = await _plan_with_repositories(
        client, project["id"], [source_url, package_url]
    )

    discovery = await client.post(
        f"/api/blueprints/{planned['blueprint_version_id']}/discovery",
        json={"repository_urls": [source_url, package_url]},
    )
    assert discovery.status_code == 200, discovery.text
    plan = discovery.json()["reuse_plans"]["authentication"]
    assert plan["mode"] in {"package", "sdk"}
    assert plan["dependency"]["name"] == "@reforge-fixtures/auth-sdk"
    assert plan["integration"]["repository_url"] == package_url


async def test_deployable_service_gets_service_contract_and_deploy_descriptor(
    client: AsyncClient,
):
    url = "https://example.invalid/fixtures/reuse-service-auth"
    project, planned, original = await _prepare(client, url)

    discovery = await client.post(
        f"/api/blueprints/{planned['blueprint_version_id']}/discovery",
        json={"repository_urls": [url]},
    )
    assert discovery.status_code == 200, discovery.text
    result = discovery.json()
    assert result["requires_approval"] is True

    plan = result["reuse_plans"]["authentication"]
    assert plan["mode"] == "service"
    assert plan["priority"] == 3
    assert plan["strategy"] == "adapt_pattern"
    assert plan["integration"]["service"]["upstream_url"] == url
    env_names = {item["name"] for item in plan["integration"]["env_vars"]}
    assert env_names == {
        "AUTHENTICATION_SERVICE_URL",
        "AUTHENTICATION_SERVICE_TOKEN",
    }

    versions = await _blueprints(client, project["id"])
    upgraded = next(row for row in versions if row["id"] == result["blueprint_version_id"])
    module = next(
        item for item in upgraded["document"]["modules"] if item["id"] == "authentication"
    )
    assert module["composition_strategy"] == "adapt_pattern"
    assert module["integration"]["mode"] == "service"
    assert module["integration"]["service"]["deployment"] == "container"
    assert original["document"]["modules"][0].get("integration") is None

    build = await _run_build_after_approval(client, project["id"], upgraded["id"])

    manifest = await _manifest(client, build["id"])
    integration = next(
        row for row in manifest["integrations"] if row["module_id"] == "authentication"
    )
    assert integration["mode"] == "service"
    assert integration["service"]["upstream_url"] == url

    files = await _archive_files(client, build["id"])
    descriptor = json.loads(files["deploy/authentication.service.json"])
    assert descriptor["mode"] == "service"
    assert descriptor["upstream"] == url
    assert descriptor["health_path"] == "/health"
    assert {item["name"] for item in descriptor["env_vars"]} == {
        "AUTHENTICATION_SERVICE_URL",
        "AUTHENTICATION_SERVICE_TOKEN",
    }

    env_contract = files["config/integration.env.example"].decode()
    assert "AUTHENTICATION_SERVICE_URL=" in env_contract
    assert "AUTHENTICATION_SERVICE_TOKEN=" in env_contract

    client_source = files["src/modules/authentication/index.ts"].decode()
    assert "AUTHENTICATION_SERVICE_URL" in client_source
    assert "await fetch(" in client_source
    # The upstream implementation is deployed and consumed, never rewritten.
    assert "createSession" not in client_source
    assert "startServer" not in client_source
    assert not any(name.startswith("src/modules/authentication/src/") for name in files)
    assert url in files["THIRD_PARTY_NOTICES.md"].decode()


async def test_no_reusable_surface_reason_is_persisted_and_visible(
    client: AsyncClient, settings_env, monkeypatch
):
    # Deterministically produce no candidates: no queries and no user links.
    monkeypatch.setattr(settings_env, "discovery_max_queries_per_module", 0)
    await signup(client)
    project = await create_project(client)
    planned = await _plan_with_repositories(client, project["id"], [])

    discovery = await client.post(
        f"/api/blueprints/{planned['blueprint_version_id']}/discovery", json={}
    )
    assert discovery.status_code == 200, discovery.text
    result = discovery.json()
    plan = result["reuse_plans"]["authentication"]
    assert plan["mode"] == "none"
    reason = plan["integration"]["generated_reason"]
    assert reason and "reusable" in reason.lower()
    assert result["requires_approval"] is True

    # The reason is part of the blueprint version the user must approve.
    project_detail = (await client.get(f"/api/projects/{project['id']}")).json()
    assert project_detail["current_blueprint_version_id"] == result["blueprint_version_id"]
    blueprint = (
        await client.get(f"/api/blueprints/{result['blueprint_version_id']}")
    ).json()
    module = next(
        item for item in blueprint["document"]["modules"] if item["id"] == "authentication"
    )
    assert module["integration"]["mode"] == "none"
    assert module["integration"]["generated_reason"] == reason


async def test_openapi_contract_becomes_api_integration_before_approval(client: AsyncClient):
    url = "https://example.invalid/fixtures/reuse-api-auth"
    project, planned, original = await _prepare(client, url)

    discovery = await client.post(
        f"/api/blueprints/{planned['blueprint_version_id']}/discovery",
        json={"repository_urls": [url]},
    )
    assert discovery.status_code == 200, discovery.text
    result = discovery.json()
    assert result["requires_approval"] is True

    plan = result["reuse_plans"]["authentication"]
    assert plan["mode"] == "hosted_api"
    assert plan["strategy"] == "adapt_pattern"
    assert plan["priority"] == 1
    env_names = {item["name"] for item in plan["integration"]["env_vars"]}
    assert "AUTHENTICATION_API_BASE_URL" in env_names
    assert "AUTHENTICATION_API_KEY" in env_names

    versions = await _blueprints(client, project["id"])
    upgraded = next(row for row in versions if row["id"] == result["blueprint_version_id"])
    module = next(
        item for item in upgraded["document"]["modules"] if item["id"] == "authentication"
    )
    assert module["composition_strategy"] == "adapt_pattern"
    assert module["integration"]["mode"] == "hosted_api"
    assert module["integration"]["base_url"] == "https://api.reuse-auth.example/v1"
    assert original["document"]["modules"][0].get("integration") is None

    build = await _run_build_after_approval(client, project["id"], upgraded["id"])

    manifest = await _manifest(client, build["id"])
    assert manifest["module_composition"]["authentication"] == "adapt_pattern"
    integration = next(
        row for row in manifest["integrations"] if row["module_id"] == "authentication"
    )
    assert integration["mode"] == "hosted_api"
    assert integration["base_url"] == "https://api.reuse-auth.example/v1"

    files = await _archive_files(client, build["id"])
    client_source = files["src/modules/authentication/index.ts"].decode()
    assert "AUTHENTICATION_API_BASE_URL" in client_source
    assert "AUTHENTICATION_API_KEY" in client_source
    assert "await fetch(" in client_source
    env_contract = files["config/integration.env.example"].decode()
    assert "AUTHENTICATION_API_BASE_URL=" in env_contract
    assert "AUTHENTICATION_API_KEY=" in env_contract
    assert not any(name.startswith("src/modules/authentication/src/") for name in files)
    notices = files["THIRD_PARTY_NOTICES.md"].decode()
    assert url in notices
