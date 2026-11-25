"""Select the LLM provider from settings (task models stay provider agnostic)."""

from __future__ import annotations

from reforge_api.providers.llm.base import LLMProvider
from reforge_api.providers.llm.fake import FakeLLMProvider
from reforge_api.providers.llm.openai_compat import OpenAICompatibleProvider
from reforge_api.settings import Settings, get_settings

_provider: LLMProvider | None = None


def build_provider(settings: Settings | None = None) -> LLMProvider:
    selected = settings or get_settings()
    if selected.llm_provider in {"fake", "none", ""}:
        return FakeLLMProvider()
    if selected.llm_provider in {"openai", "openai_compat", "aimlapi", "ai-ml-api"}:
        return OpenAICompatibleProvider(selected)
    raise ValueError(f"unsupported LLM_PROVIDER: {selected.llm_provider}")


def get_llm_provider() -> LLMProvider:
    global _provider
    if _provider is None:
        _provider = build_provider()
    return _provider


def reset_llm_provider() -> None:
    global _provider
    _provider = None
