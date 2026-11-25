"""Phase 1 gate: authentication, ownership, CRUD, durable events."""

from __future__ import annotations

from httpx import AsyncClient

from tests.support import create_project, signup


async def test_protected_routes_reject_anonymous(client: AsyncClient):
    response = await client.get("/api/projects")
    assert response.status_code == 401
    body = response.json()
    assert body["error"]["code"] == "unauthorized"
    assert body["error"]["request_id"] or response.headers.get("x-request-id")


async def test_readiness_aliases_are_served(client: AsyncClient):
    for path in ("/ready", "/health/ready", "/api/ready"):
        response = await client.get(path)
        assert response.status_code == 200, path
        assert response.json()["status"] == "ready"


async def test_metrics_endpoint_exposes_counters(client: AsyncClient):
    await signup(client, "metrics@example.com")
    await create_project(client, "Metrics")
    response = await client.get("/health/metrics")
    assert response.status_code == 200
    body = response.json()
    assert "timings" in body
    assert body["counters"]["events.published{event_type=project.created}"] >= 1


async def test_register_login_logout_flow(client: AsyncClient):
    user = await signup(client)
    assert user["email"] == "ada@example.com"

    me = await client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["id"] == user["id"]

    logout = await client.post("/api/auth/logout")
    assert logout.status_code == 200
    assert (await client.get("/api/auth/me")).status_code == 401

    login = await client.post(
        "/api/auth/login", json={"email": "ada@example.com", "password": "correct-horse-1"}
    )
    assert login.status_code == 200
    assert (await client.get("/api/auth/me")).status_code == 200


async def test_duplicate_email_and_bad_password_are_rejected(client: AsyncClient):
    await signup(client)
    duplicate = await client.post(
        "/api/auth/register",
        json={"email": "ada@example.com", "password": "another-password-1"},
    )
    assert duplicate.status_code == 409

    bad = await client.post(
        "/api/auth/login", json={"email": "ada@example.com", "password": "wrong-password"}
    )
    assert bad.status_code == 401


async def test_short_password_is_rejected(client: AsyncClient):
    response = await client.post(
        "/api/auth/register", json={"email": "tiny@example.com", "password": "short"}
    )
    assert response.status_code == 422


async def test_projects_are_isolated_between_users(client: AsyncClient, second_client: AsyncClient):
    await signup(client, "owner@example.com")
    project = await create_project(client)

    await signup(second_client, "intruder@example.com")
    forbidden = await second_client.get(f"/api/projects/{project['id']}")
    assert forbidden.status_code == 403
    assert forbidden.json()["error"]["code"] == "forbidden"

    listed = await second_client.get("/api/projects")
    assert listed.json() == []


async def test_project_crud_and_events_are_durable(client: AsyncClient):
    await signup(client)
    project = await create_project(client)

    patched = await client.patch(f"/api/projects/{project['id']}", json={"name": "Renamed"})
    assert patched.status_code == 200
    assert patched.json()["name"] == "Renamed"

    listed = await client.get("/api/projects")
    assert [row["id"] for row in listed.json()] == [project["id"]]

    events = await client.get(f"/api/projects/{project['id']}/events/replay")
    assert events.status_code == 200
    types = [event["type"] for event in events.json()]
    assert "project.created" in types
    assert "project.updated" in types

    deleted = await client.delete(f"/api/projects/{project['id']}")
    assert deleted.status_code == 200
    assert (await client.get(f"/api/projects/{project['id']}")).status_code == 404


async def test_event_stream_resumes_from_last_event_id(client: AsyncClient, app):
    import asyncio

    from reforge_api.domain.projects import create_project as service_create
    from reforge_api.events.sse import event_stream

    await signup(client)
    factory = app.state.test_factory
    async with factory() as db:
        user_id = (await db.execute(__import__("sqlalchemy").text("select id from users"))).scalar_one()
        project = await service_create(db, owner_id=user_id, name="Stream")
        await db.commit()
        project_id = project.id

    generator = event_stream(factory, project_id=project_id)
    first = await anext(generator)
    assert "project.created" in first
    cursor = first.splitlines()[0].removeprefix("id: ").strip()
    await generator.aclose()

    resumed = event_stream(factory, project_id=project_id, last_event_id=cursor)
    with __import__("pytest").raises(TimeoutError):
        await asyncio.wait_for(anext(resumed), timeout=0.3)
    await resumed.aclose()
