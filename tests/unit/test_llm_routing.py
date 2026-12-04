"""Unit tests for multi-provider LLM routing and OpenAI-compatible resilience."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
from reforge_api.providers.llm.base import LLMProviderError
from reforge_api.providers.llm.openai_compat import OpenAICompatibleProvider, extract_json_object
from reforge_api.providers.llm.registry import build_provider
from reforge_api.providers.llm.router import PLANNING_TASKS, RoutedLLMProvider
from reforge_api.settings import Settings


class _StubProvider:
    def __init__(self, name: str) -> None:
        self.name = name
        self.calls: list[tuple[str, str]] = []
        self.closed = False

    async def complete_json(
        self,
        *,
        task: str,
        system: str,
        user: str,
        schema_hint: dict[str, Any] | None = None,
        max_tokens: int = 4096,
    ) -> dict[str, Any]:
        self.calls.append(("complete_json", task))
        return {"provider": self.name, "task": task}

    async def embed(self, texts: list[str], *, task: str = "embedding") -> list[list[float]]:
        self.calls.append(("embed", task))
        return [[1.0, 0.0] for _ in texts]

    async def aclose(self) -> None:
        self.closed = True


def test_extract_json_object_handles_plain_fenced_and_wrapped() -> None:
    assert extract_json_object('{"ok": true}') == {"ok": True}
    assert extract_json_object('```json\n{"ok": true, "n": 2}\n```') == {"ok": True, "n": 2}
    assert extract_json_object('Here is the result:\n{"status": "pass"}\nThanks!') == {
        "status": "pass"
    }
    with pytest.raises(ValueError):
        extract_json_object("[1, 2, 3]")
    with pytest.raises(ValueError):
        extract_json_object("")


def test_extract_json_object_repairs_raw_control_chars_in_strings() -> None:
    raw = '{"html": "<!doctype html>\n<html>\n<body>\t<h1>Hi</h1>\n</body>\n</html>"}'
    parsed = extract_json_object(raw)
    assert parsed["html"] == (
        "<!doctype html>\n<html>\n<body>\t<h1>Hi</h1>\n</body>\n</html>"
    )
    # pre-escaped sequences remain intact (not double-escaped)
    ok = extract_json_object('{"a": "line1\\nline2"}')
    assert ok["a"] == "line1\nline2"


async def test_routed_provider_splits_planning_embeddings_and_other_tasks() -> None:
    gemini = _StubProvider("gemini")
    openrouter = _StubProvider("openrouter")
    router = RoutedLLMProvider(
        default_provider=openrouter,
        planning_provider=gemini,
        embedding_provider=gemini,
    )

    for task in PLANNING_TASKS:
        result = await router.complete_json(task=task, system="s", user="u")
        assert result["provider"] == "gemini"

    for task in ("analysis", "selection", "integration", "preview_edit", "repair", "review"):
        result = await router.complete_json(task=task, system="s", user="u")
        assert result["provider"] == "openrouter"

    vectors = await router.embed(["hello"])
    assert len(vectors) == 1
    assert ("embed", "embedding") in gemini.calls
    assert ("embed", "embedding") not in openrouter.calls

    await router.aclose()
    assert gemini.closed is True
    assert openrouter.closed is True


def test_registry_builds_hybrid_gemini_and_openrouter() -> None:
    settings = Settings(
        llm_provider="hybrid",
        llm_planning_provider="gemini",
        llm_embedding_provider="gemini",
        gemini_api_key="test-gemini-key",
        open_router_key="test-or-key",
        llm_model_planning="gemini-3.8-flash",
        llm_model_requirements="gemini-3.8-flash",
        llm_model_decomposition="gemini-3.8-flash",
        llm_model_architecture="gemini-3.8-flash",
        llm_model_analysis="nvidia/nemotron-3-ultra-550b-a55b:free",
        llm_model_embedding="gemini-embedding-001",
    )
    provider = build_provider(settings)
    assert isinstance(provider, RoutedLLMProvider)
    assert provider.provider_for_task("planning").name == "gemini"
    assert provider.provider_for_task("requirements").name == "gemini"
    assert provider.provider_for_task("decomposition").name == "gemini"
    assert provider.provider_for_task("architecture").name == "gemini"
    assert provider.provider_for_task("embedding").name == "gemini"
    assert provider.provider_for_task("analysis").name == "openrouter"
    assert provider.provider_for_task("preview_edit").name == "openrouter"
    assert settings.model_for_task("preview_edit") == settings.llm_model_integration
    assert provider.provider_for_task("repair").name == "openrouter"
    assert provider.provider_for_task("review").name == "openrouter"


def test_registry_errors_when_hybrid_keys_missing() -> None:
    settings = Settings(
        llm_provider="hybrid",
        llm_planning_provider="gemini",
        gemini_api_key="",
        open_router_key="test-or-key",
        llm_api_key="",
    )
    with pytest.raises(LLMProviderError, match="GEMINI_API_KEY"):
        build_provider(settings)


async def test_openai_compat_retries_429_and_falls_back_to_next_model() -> None:
    seen_models: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        seen_models.append(body["model"])
        if body["model"] == "primary:free":
            return httpx.Response(429, json={"error": {"message": "rate limited"}})
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": '```json\n{"fixed": true}\n```'}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5},
            },
        )

    client = httpx.AsyncClient(
        base_url="https://openrouter.ai/api/v1",
        transport=httpx.MockTransport(handler),
    )
    settings = Settings(
        llm_provider="openrouter",
        open_router_key="test-key",
        llm_model_analysis="primary:free",
        llm_max_retries=0,
    )
    provider = OpenAICompatibleProvider(
        settings,
        api_key="test-key",
        base_url="https://openrouter.ai/api/v1",
        fallback_models=["fallback:free"],
        max_retries=0,
        client=client,
    )
    result = await provider.complete_json(task="analysis", system="sys", user="usr")
    assert result == {"fixed": True}
    assert seen_models == ["primary:free", "fallback:free"]
    await provider.aclose()


async def test_openai_compat_drops_response_format_when_model_rejects_it() -> None:
    calls: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        calls.append(body)
        if "response_format" in body:
            return httpx.Response(400, text="response_format json_object is not supported")
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": '{"ok": true}'}}]},
        )

    client = httpx.AsyncClient(
        base_url="https://openrouter.ai/api/v1",
        transport=httpx.MockTransport(handler),
    )
    settings = Settings(llm_provider="openrouter", open_router_key="test-key", llm_max_retries=0)
    provider = OpenAICompatibleProvider(
        settings,
        api_key="test-key",
        base_url="https://openrouter.ai/api/v1",
        max_retries=0,
        client=client,
    )
    result = await provider.complete_json(task="analysis", system="sys", user="usr")
    assert result == {"ok": True}
    assert len(calls) == 2
    assert "response_format" in calls[0]
    assert "response_format" not in calls[1]
    await provider.aclose()


async def test_routed_provider_falls_back_to_default_on_primary_error() -> None:
    class _FailingPrimary(_StubProvider):
        async def complete_json(self, **kwargs: Any) -> dict[str, Any]:
            raise LLMProviderError("HTTP 503 overloaded")

    primary = _FailingPrimary("gemini")
    default = _StubProvider("openrouter")
    router = RoutedLLMProvider(default_provider=default, planning_provider=primary)

    result = await router.complete_json(task="requirements", system="s", user="u")
    assert result == {"provider": "openrouter", "task": "requirements"}


async def test_openai_compat_caches_404_unavailable_models() -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        seen.append(body["model"])
        if body["model"] == "missing-model":
            return httpx.Response(404, json={"error": {"message": "not found"}})
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"ok": true}'}}]})

    client = httpx.AsyncClient(
        base_url="https://generativelanguage.googleapis.com/v1beta/openai",
        transport=httpx.MockTransport(handler),
    )
    settings = Settings(llm_provider="gemini", gemini_api_key="k", llm_model_planning="missing-model")
    provider = OpenAICompatibleProvider(
        settings,
        api_key="k",
        base_url="https://generativelanguage.googleapis.com/v1beta/openai",
        fallback_models=["gemini-3-flash-preview"],
        max_retries=0,
        client=client,
    )
    assert await provider.complete_json(task="planning", system="s", user="u") == {"ok": True}
    assert await provider.complete_json(task="planning", system="s", user="u") == {"ok": True}
    assert seen == ["missing-model", "gemini-3-flash-preview", "gemini-3-flash-preview"]
    await provider.aclose()
