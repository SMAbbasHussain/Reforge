"""BYOK gate: secret storage, provider building and credential resolution."""

from __future__ import annotations

import pytest
from reforge_api.domain.models import Project, ProviderCredential, User
from reforge_api.providers.llm.base import LLMProviderError
from reforge_api.providers.llm.byok import (
    build_credential_provider,
    reset_byok_cache,
    resolve_llm_for_project,
    resolve_llm_for_user,
    resolve_models,
)
from reforge_api.security.secret_store import (
    SecretBox,
    SecretStoreError,
    decrypt_secret,
    encrypt_secret,
    key_hint,
)
from reforge_api.settings import Settings
from reforge_api.shared.ids import new_id

MASTER = "unit-test-master-key"


def settings(**overrides) -> Settings:
    payload = {
        "credential_encryption_key": MASTER,
        "llm_provider": "fake",
        "byok_enabled": True,
        "byok_allow_server_fallback": True,
    }
    payload.update(overrides)
    return Settings(**payload)


def test_secret_box_round_trip_and_tamper_detection() -> None:
    box = SecretBox.from_settings(settings())
    token = box.encrypt("sk-live-secret-value")
    assert "sk-live-secret-value" not in token
    assert box.decrypt(token) == "sk-live-secret-value"
    parts = token.split(".")
    parts[3] = parts[3][:-2] + ("AA" if parts[3][-2:] != "AA" else "BB")
    with pytest.raises(SecretStoreError):
        box.decrypt(".".join(parts))
    with pytest.raises(SecretStoreError):
        SecretBox(b"another-master-key-material-32byt").decrypt(token)
    with pytest.raises(SecretStoreError):
        box.decrypt("not-a-token")


def test_key_hint_never_reveals_the_secret() -> None:
    assert key_hint("sk-abcdefgh1234") == "••••1234"
    assert key_hint("ab") == "••••"


async def test_credential_is_encrypted_at_rest_and_builds_a_provider() -> None:
    selected = settings()
    plaintext = "sk-test-1234567890"
    credential = ProviderCredential(
        id=new_id("pck"),
        user_id="usr_owner",
        scope="user",
        scope_key="user",
        provider="openai",
        label="Personal OpenAI",
        encrypted_api_key=encrypt_secret(plaintext, selected),
        key_hint=key_hint(plaintext),
        model_overrides={"planning": "gpt-4o"},
    )
    assert plaintext not in credential.encrypted_api_key
    assert decrypt_secret(credential.encrypted_api_key, selected) == plaintext

    provider = build_credential_provider(credential, selected)
    assert provider.name == "byok:openai"
    assert provider._client.headers["authorization"] == f"Bearer {plaintext}"
    assert resolve_models(credential)["planning"] == "gpt-4o"
    await provider.aclose()


async def test_custom_provider_requires_a_base_url() -> None:
    credential = ProviderCredential(
        id=new_id("pck"),
        user_id="usr_owner",
        scope="user",
        scope_key="user",
        provider="custom",
        encrypted_api_key=encrypt_secret("sk-test-1234", settings()),
        model_overrides={},
    )
    with pytest.raises(LLMProviderError, match="base URL"):
        build_credential_provider(credential, settings())


async def test_resolution_prefers_project_then_user_then_server(session) -> None:
    reset_byok_cache()
    selected = settings()
    session.add(
        User(id="usr_owner", email="owner@example.com", password_hash="x", display_name="Owner")
    )
    session.add(
        Project(
            id="prj_one",
            owner_id="usr_owner",
            name="Demo",
            target_license="PROPRIETARY",
            target_chassis={},
            canonical_schema={},
        )
    )
    await session.flush()

    server = await resolve_llm_for_user(session, "usr_owner", settings=selected)
    assert server.source == "server"

    session.add(
        ProviderCredential(
            id="pck_user",
            user_id="usr_owner",
            scope="user",
            scope_key="user",
            provider="openai",
            encrypted_api_key=encrypt_secret("sk-user-1234567", selected),
            model_overrides={},
        )
    )
    await session.flush()
    reset_byok_cache()
    user_resolution = await resolve_llm_for_user(session, "usr_owner", settings=selected)
    assert user_resolution.source == "user"
    assert user_resolution.credential_id == "pck_user"

    project = await session.get(Project, "prj_one")
    assert project is not None
    session.add(
        ProviderCredential(
            id="pck_project",
            user_id="usr_owner",
            project_id="prj_one",
            scope="project",
            scope_key="project:prj_one",
            provider="groq",
            encrypted_api_key=encrypt_secret("gsk-project-12345", selected),
            model_overrides={"planning": "llama-3.3-70b-versatile"},
        )
    )
    await session.flush()
    reset_byok_cache()
    project_resolution = await resolve_llm_for_project(session, project, settings=selected)
    assert project_resolution.source == "project"
    assert project_resolution.credential_id == "pck_project"
    assert project_resolution.models["planning"] == "llama-3.3-70b-versatile"
    await project_resolution.provider.aclose()


async def test_resolution_refuses_without_key_when_fallback_disabled(session) -> None:
    reset_byok_cache()
    selected = settings(byok_allow_server_fallback=False)
    session.add(
        User(id="usr_two", email="two@example.com", password_hash="x", display_name="Two")
    )
    await session.flush()
    with pytest.raises(LLMProviderError, match="server fallback is disabled"):
        await resolve_llm_for_user(session, "usr_two", settings=selected)
