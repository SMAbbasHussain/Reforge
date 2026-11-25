"""Contract tests for provider interfaces and the event schema (docs 26)."""

from __future__ import annotations

from pathlib import Path

import pytest
from reforge_api.domain.models import Event
from reforge_api.events.bus import publish
from reforge_api.events.types import EVENT_SCHEMA_VERSION, EventType
from reforge_api.providers.github import (
    FixtureRepositoryProvider,
    GitHubProvider,
    RepositoryProvider,
    RepositorySearchQuery,
)
from reforge_api.providers.llm import FakeLLMProvider, LLMProvider, LLMProviderError
from reforge_api.providers.llm.openai_compat import OpenAICompatibleProvider
from reforge_api.settings import get_settings
from reforge_api.shared.errors import ProviderError

FIXTURES = Path(__file__).parent.parent / "fixtures" / "repos"


async def test_fake_llm_satisfies_the_provider_protocol():
    provider = FakeLLMProvider()
    assert isinstance(provider, LLMProvider)
    payload = await provider.complete_json(
        task="requirements", system="", user="Build a chat app with login and file upload"
    )
    assert payload["requirements"]
    assert {"id", "statement", "type"} <= set(payload["requirements"][0])

    decomposition = await provider.complete_json(
        task="decomposition", system="", user="Build a chat app with login and file upload"
    )
    module_ids = {module["id"] for module in decomposition["modules"]}
    assert {"authentication", "messaging", "file-management"} <= module_ids
    for dependency in decomposition["module_dependencies"]:
        assert dependency["source_module_id"] in module_ids
        assert dependency["target_module_id"] in module_ids

    architecture = await provider.complete_json(task="architecture", system="", user="chat app")
    assert architecture["stack"]["language"] == "typescript"


async def test_fake_embeddings_are_deterministic_and_sized():
    provider = FakeLLMProvider()
    first = await provider.embed(["hello world"])
    second = await provider.embed(["hello world"])
    other = await provider.embed(["something else"])
    assert first == second
    assert first != other
    assert len(first[0]) == provider.dimension == get_settings().llm_embedding_dim
    assert all(-1.0 <= value <= 1.0 for value in first[0])


async def test_fixture_provider_satisfies_the_repository_protocol():
    provider = FixtureRepositoryProvider(FIXTURES)
    assert isinstance(provider, RepositoryProvider)

    results = await provider.search_repositories(RepositorySearchQuery(query="authentication"))
    assert results
    names = {result.name for result in results}
    assert "auth-module" in names

    repository = results[0]
    commit = await provider.get_commit(repository.provider_repository_id, "main")
    assert len(commit.sha) == 64
    assert commit.sha == (await provider.get_commit(repository.provider_repository_id, "main")).sha

    tree = await provider.get_tree(repository.provider_repository_id, commit.sha)
    assert any(entry.path.endswith(".ts") for entry in tree)

    file_text = await provider.get_file(
        repository.provider_repository_id, commit.sha, "src/index.ts"
    )
    assert "export" in file_text


async def test_fixture_provider_blocks_path_traversal():
    provider = FixtureRepositoryProvider(FIXTURES)
    repository = (await provider.search_repositories(RepositorySearchQuery(query="auth-module")))[0]
    commit = await provider.get_commit(repository.provider_repository_id, "main")
    with pytest.raises(ProviderError):
        await provider.get_file(repository.provider_repository_id, commit.sha, "../../etc/passwd")


async def test_github_provider_requires_a_token(settings_env, monkeypatch):
    monkeypatch.setattr(settings_env, "github_token", "")
    provider = GitHubProvider(settings_env)
    try:
        with pytest.raises(ProviderError):
            await provider.search_repositories(RepositorySearchQuery(query="auth"))
    finally:
        await provider.aclose()


def test_openai_provider_requires_a_key(settings_env, monkeypatch):
    monkeypatch.setattr(settings_env, "llm_api_key", "")
    with pytest.raises(LLMProviderError):
        OpenAICompatibleProvider(settings_env)


async def test_published_events_carry_a_schema_version(session):
    from reforge_api.domain.models import User
    from reforge_api.domain.projects import create_project

    user = User(
        id="usr_contract",
        email="contract@example.com",
        password_hash="x",
        display_name="Contract",
    )
    session.add(user)
    await session.flush()
    project = await create_project(session, owner_id=user.id, name="Contract")
    event = await publish(
        session,
        project_id=project.id,
        event_type=EventType.BUILD_STARTED,
        payload={"build_id": "bld_1"},
    )
    await session.flush()
    stored = await session.get(Event, event.id)
    assert stored.schema_version == EVENT_SCHEMA_VERSION
    assert stored.event_type == "build.started"
    assert stored.payload == {"build_id": "bld_1"}
    assert isinstance(stored.id, int)
