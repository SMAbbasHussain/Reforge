"""Provider credential API gate: scoping, secrecy and effective resolution."""

from __future__ import annotations

from httpx import AsyncClient

from tests.conftest import create_project, signup

API_KEY = "sk-live-1234567890"


async def _save_key(client: AsyncClient, **overrides):
    payload = {
        "provider": "openai",
        "api_key": API_KEY,
        "label": "Personal OpenAI",
    }
    payload.update(overrides)
    return await client.post("/api/provider-keys", json=payload)


async def test_provider_key_is_saved_without_exposing_the_secret(client: AsyncClient) -> None:
    await signup(client)
    response = await _save_key(client)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["key_hint"] == "••••7890"
    assert API_KEY not in response.text

    listed = await client.get("/api/provider-keys")
    assert listed.status_code == 200
    assert len(listed.json()) == 1
    assert API_KEY not in listed.text

    status = await client.get("/api/provider-keys/status")
    data = status.json()
    assert data["active_source"] == "user"
    assert data["active_provider"] == "byok:openai"
    assert data["active_models"]["planning"]
    assert {preset["slug"] for preset in data["presets"]} >= {"openai", "openrouter", "gemini"}


async def test_project_key_overrides_user_key_for_that_project(client: AsyncClient) -> None:
    await signup(client)
    project = await create_project(client)
    assert (await _save_key(client)).status_code == 200

    scoped = await _save_key(
        client,
        provider="groq",
        api_key="gsk-project-abcdef",
        project_id=project["id"],
        models={"planning": "llama-3.3-70b-versatile"},
    )
    assert scoped.status_code == 200, scoped.text
    assert scoped.json()["scope"] == "project"

    status = await client.get("/api/provider-keys/status", params={"project_id": project["id"]})
    data = status.json()
    assert data["active_source"] == "project"
    assert data["active_provider"] == "byok:groq"
    assert data["active_models"]["planning"] == "llama-3.3-70b-versatile"
    assert len(data["credentials"]) == 2

    other_project = await create_project(client, name="Another project")
    other_status = await client.get(
        "/api/provider-keys/status", params={"project_id": other_project["id"]}
    )
    assert other_status.json()["active_source"] == "user"


async def test_provider_key_validation_and_test_error_path(client: AsyncClient) -> None:
    await signup(client)
    missing_base = await _save_key(client, provider="custom")
    assert missing_base.status_code == 422

    unsupported = await _save_key(client, provider="not-a-provider")
    assert unsupported.status_code == 422

    created = await _save_key(
        client,
        provider="custom",
        api_key="sk-local-probe",
        base_url="http://127.0.0.1:9",
        models={"planning": "local-model"},
    )
    assert created.status_code == 200, created.text
    result = await client.post(f"/api/provider-keys/{created.json()['id']}/test")
    assert result.status_code == 200
    body = result.json()
    assert body["ok"] is False
    assert body["error"]


async def test_provider_keys_are_private_to_their_owner(client: AsyncClient, second_client: AsyncClient) -> None:
    await signup(client, "owner@example.com")
    await signup(second_client, "intruder@example.com")
    created = await _save_key(client)
    credential_id = created.json()["id"]

    assert (await second_client.get("/api/provider-keys")).json() == []
    deleted = await second_client.delete(f"/api/provider-keys/{credential_id}")
    assert deleted.status_code == 404
    tested = await second_client.post(f"/api/provider-keys/{credential_id}/test")
    assert tested.status_code == 404

    removed = await client.delete(f"/api/provider-keys/{credential_id}")
    assert removed.status_code == 200
    assert (await client.get("/api/provider-keys")).json() == []
