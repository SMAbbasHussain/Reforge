"""Shared test harness.

The suite runs against SQLite with deterministic fake providers, so every phase
gate is verifiable without Docker, Postgres, network access or model keys.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite://")
os.environ.setdefault("LLM_PROVIDER", "fake")
os.environ.setdefault("REPOSITORY_PROVIDER", "fixture")
os.environ.setdefault("STORAGE_BACKEND", "local")
os.environ.setdefault("SANDBOX_MODE", "fake")
os.environ.setdefault("REFORGE_ENV", "test")

import pytest  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from reforge_api.db import get_session, get_session_factory  # noqa: E402
from reforge_api.domain.models import Base  # noqa: E402
from reforge_api.execution.sandbox import FakeSandbox, reset_sandbox, set_sandbox  # noqa: E402
from reforge_api.providers.github import reset_repository_provider  # noqa: E402
from reforge_api.providers.llm.registry import reset_llm_provider  # noqa: E402
from reforge_api.providers.storage import reset_artifact_store  # noqa: E402
from reforge_api.settings import get_settings  # noqa: E402
from sqlalchemy.ext.asyncio import (  # noqa: E402
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

FIXTURE_ROOT = Path(__file__).parent / "fixtures" / "repos"


@pytest.fixture(autouse=True)
def settings_env(tmp_path, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "data_dir", tmp_path / "data")
    monkeypatch.setattr(settings, "workspace_dir", tmp_path / "workspaces")
    monkeypatch.setattr(settings, "fixture_repos_dir", FIXTURE_ROOT)
    monkeypatch.setattr(settings, "sandbox_mode", "fake")
    monkeypatch.setattr(settings, "llm_provider", "fake")
    monkeypatch.setattr(settings, "repository_provider", "fixture")
    monkeypatch.setattr(settings, "storage_backend", "local")
    monkeypatch.setattr(settings, "cookie_secure", False)
    monkeypatch.setattr(settings, "build_stage_max_attempts", 2)
    monkeypatch.setattr(settings, "build_max_repair_attempts", 1)
    settings.ensure_directories()
    reset_artifact_store()
    reset_llm_provider()
    reset_repository_provider()
    reset_sandbox()
    set_sandbox(FakeSandbox())
    yield settings
    reset_artifact_store()
    reset_llm_provider()
    reset_repository_provider()
    reset_sandbox()


@pytest.fixture
async def engine(tmp_path) -> AsyncIterator[AsyncEngine]:
    database = tmp_path / "reforge.sqlite"
    engine = create_async_engine(
        f"sqlite+aiosqlite:///{database.as_posix()}", connect_args={"check_same_thread": False}
    )
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    yield engine
    await engine.dispose()


@pytest.fixture
async def session(engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as db:
        yield db


@pytest.fixture
def app(engine: AsyncEngine):
    from reforge_api.main import create_app

    application = create_app()
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async def _session_override() -> AsyncIterator[AsyncSession]:
        async with factory() as db:
            yield db

    application.dependency_overrides[get_session] = _session_override
    application.dependency_overrides[get_session_factory] = lambda: factory
    application.state.test_factory = factory
    yield application
    application.dependency_overrides.clear()


@pytest.fixture
async def client(app) -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as http:
        yield http


@pytest.fixture
async def second_client(app) -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as http:
        yield http


async def signup(client: AsyncClient, email: str = "ada@example.com", password: str = "correct-horse-1"):
    response = await client.post(
        "/api/auth/register",
        json={"email": email, "password": password, "display_name": "Ada"},
    )
    assert response.status_code == 201, response.text
    return response.json()


async def create_project(client: AsyncClient, name: str = "Example Messenger") -> dict:
    response = await client.post("/api/projects", json={"name": name, "description": ""})
    assert response.status_code == 201, response.text
    return response.json()
