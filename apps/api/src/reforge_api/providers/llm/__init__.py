"""Provider-agnostic LLM access (docs 12, 29)."""

from reforge_api.providers.llm.base import LLMProvider, LLMProviderError
from reforge_api.providers.llm.byok import (
    LLMResolution,
    build_credential_provider,
    provider_presets,
    reset_byok_cache,
    resolve_llm_for_project,
    resolve_llm_for_user,
)
from reforge_api.providers.llm.fake import FakeLLMProvider
from reforge_api.providers.llm.openai_compat import OpenAICompatibleProvider
from reforge_api.providers.llm.registry import build_provider, get_llm_provider, reset_llm_provider
from reforge_api.providers.llm.router import RoutedLLMProvider

__all__ = [
    "FakeLLMProvider",
    "LLMProvider",
    "LLMProviderError",
    "LLMResolution",
    "OpenAICompatibleProvider",
    "RoutedLLMProvider",
    "build_credential_provider",
    "build_provider",
    "get_llm_provider",
    "provider_presets",
    "reset_byok_cache",
    "reset_llm_provider",
    "resolve_llm_for_project",
    "resolve_llm_for_user",
]
