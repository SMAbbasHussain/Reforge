"""Select the LLM provider from settings (task models stay provider agnostic)."""

from __future__ import annotations

from reforge_api.providers.llm.base import LLMProvider, LLMProviderError
from reforge_api.providers.llm.fake import FakeLLMProvider
from reforge_api.providers.llm.openai_compat import OpenAICompatibleProvider
from reforge_api.providers.llm.router import RoutedLLMProvider
from reforge_api.settings import Settings, get_settings

_provider: LLMProvider | None = None


def _build_gemini_provider(settings: Settings) -> OpenAICompatibleProvider:
    key = settings.gemini_api_key or settings.llm_api_key
    if not key:
        raise LLMProviderError(
            "GEMINI_API_KEY is not configured; set it in .env or use LLM_PROVIDER=fake"
        )
    return OpenAICompatibleProvider(
        settings,
        api_key=key,
        base_url=settings.gemini_base_url,
        fallback_models=settings.planning_fallback_models_list(),
        provider_name="gemini",
    )


def _build_openrouter_provider(settings: Settings) -> OpenAICompatibleProvider:
    key = settings.open_router_key or settings.llm_api_key
    if not key:
        raise LLMProviderError(
            "OPEN_ROUTER_KEY is not configured; set it in .env or use LLM_PROVIDER=fake"
        )
    return OpenAICompatibleProvider(
        settings,
        api_key=key,
        base_url=settings.openrouter_base_url,
        extra_headers={"X-Title": "Reforge", "HTTP-Referer": settings.web_origin},
        fallback_models=settings.fallback_models_list(),
        provider_name="openrouter",
    )


def build_provider(settings: Settings | None = None) -> LLMProvider:
    selected = settings or get_settings()
    mode = (selected.llm_provider or "").strip().lower()

    if mode in {"fake", "none", ""}:
        return FakeLLMProvider()

    if mode == "gemini":
        return _build_gemini_provider(selected)

    if mode == "openrouter":
        return _build_openrouter_provider(selected)

    if mode in {"hybrid", "routed"}:
        default_provider = (
            _build_openrouter_provider(selected)
            if (selected.open_router_key or "openrouter.ai" in selected.llm_base_url)
            else OpenAICompatibleProvider(
                selected, fallback_models=selected.fallback_models_list()
            )
        )
        planning_mode = (selected.llm_planning_provider or "gemini").strip().lower()
        if planning_mode == "gemini":
            planning_provider: LLMProvider = _build_gemini_provider(selected)
        elif planning_mode == "openrouter":
            planning_provider = default_provider
        else:
            planning_provider = OpenAICompatibleProvider(selected)

        embedding_mode = (selected.llm_embedding_provider or planning_mode).strip().lower()
        if embedding_mode == "gemini":
            embedding_provider: LLMProvider = (
                planning_provider
                if planning_mode == "gemini"
                else _build_gemini_provider(selected)
            )
        elif embedding_mode == "openrouter":
            embedding_provider = default_provider
        else:
            embedding_provider = default_provider

        return RoutedLLMProvider(
            default_provider=default_provider,
            planning_provider=planning_provider,
            embedding_provider=embedding_provider,
        )

    if mode in {"openai", "openai_compat", "aimlapi", "ai-ml-api"}:
        base_provider = OpenAICompatibleProvider(
            selected, fallback_models=selected.fallback_models_list()
        )
        if selected.llm_planning_provider.strip().lower() == "gemini" and selected.gemini_api_key:
            gemini = _build_gemini_provider(selected)
            embedding = (
                gemini
                if selected.llm_embedding_provider.strip().lower() == "gemini"
                else base_provider
            )
            return RoutedLLMProvider(
                default_provider=base_provider,
                planning_provider=gemini,
                embedding_provider=embedding,
            )
        return base_provider

    raise ValueError(f"unsupported LLM_PROVIDER: {selected.llm_provider}")


def get_llm_provider() -> LLMProvider:
    global _provider
    if _provider is None:
        _provider = build_provider()
    return _provider


def reset_llm_provider() -> None:
    global _provider
    _provider = None
