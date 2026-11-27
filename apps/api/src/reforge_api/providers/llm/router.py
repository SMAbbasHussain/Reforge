"""Per-task LLM router (e.g. Gemini for planning, OpenRouter free models for the rest)."""

from __future__ import annotations

from typing import Any

from reforge_observability import get_logger

from reforge_api.providers.llm.base import LLMProvider, LLMProviderError

log = get_logger(__name__)

PLANNING_TASKS = frozenset(
    {
        "planning",
        "requirements",
        "decomposition",
        "architecture",
        "presentation",
        "preview_edit",
        "product_verification",
    }
)


class RoutedLLMProvider:
    """Routes LLM calls to task-specific providers while keeping callers provider-agnostic."""

    name = "routed"

    def __init__(
        self,
        *,
        default_provider: LLMProvider,
        planning_provider: LLMProvider | None = None,
        embedding_provider: LLMProvider | None = None,
        task_providers: dict[str, LLMProvider] | None = None,
    ) -> None:
        self._default = default_provider
        self._planning = planning_provider or default_provider
        self._embedding = embedding_provider or default_provider
        self._task_providers = dict(task_providers or {})

    def provider_for_task(self, task: str) -> LLMProvider:
        if task in self._task_providers:
            return self._task_providers[task]
        if task == "embedding":
            return self._embedding
        if task in PLANNING_TASKS:
            return self._planning
        return self._default

    async def complete_json(
        self,
        *,
        task: str,
        system: str,
        user: str,
        schema_hint: dict[str, Any] | None = None,
        max_tokens: int = 4096,
    ) -> dict[str, Any]:
        provider = self.provider_for_task(task)
        try:
            return await provider.complete_json(
                task=task,
                system=system,
                user=user,
                schema_hint=schema_hint,
                max_tokens=max_tokens,
            )
        except LLMProviderError as exc:
            if provider is self._default:
                raise
            log.warning(
                "llm_provider_fallback",
                task=task,
                primary_provider=getattr(provider, "name", "primary"),
                fallback_provider=getattr(self._default, "name", "default"),
                error=str(exc),
            )
            return await self._default.complete_json(
                task=task,
                system=system,
                user=user,
                schema_hint=schema_hint,
                max_tokens=max_tokens,
            )

    async def embed(self, texts: list[str], *, task: str = "embedding") -> list[list[float]]:
        provider = self.provider_for_task(task)
        return await provider.embed(texts, task=task)

    async def aclose(self) -> None:
        seen: set[int] = set()
        for provider in (
            self._default,
            self._planning,
            self._embedding,
            *self._task_providers.values(),
        ):
            if id(provider) in seen:
                continue
            seen.add(id(provider))
            await provider.aclose()
