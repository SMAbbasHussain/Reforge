"""Bring-your-own-key LLM resolution.

Users can store their own OpenAI-compatible provider keys (OpenAI, OpenRouter,
Gemini, Groq, DeepSeek, Together, local Ollama, or any custom endpoint). A
project-scoped credential overrides a user-scoped one, and when no credential
is configured the server-configured provider is used as a fallback.

Only encrypted secrets are read from the database. Decryption happens here and
the plaintext key never leaves the provider client.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

from reforge_observability import get_logger
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from reforge_api.domain.models import Project, ProviderCredential
from reforge_api.providers.llm.base import LLMProvider, LLMProviderError
from reforge_api.providers.llm.openai_compat import OpenAICompatibleProvider
from reforge_api.providers.llm.registry import get_llm_provider
from reforge_api.providers.llm.router import RoutedLLMProvider
from reforge_api.security.secret_store import SecretStoreError, decrypt_secret
from reforge_api.settings import Settings, get_settings

log = get_logger(__name__)

TASK_NAMES: tuple[str, ...] = (
    "planning",
    "requirements",
    "decomposition",
    "architecture",
    "analysis",
    "selection",
    "integration",
    "preview_edit",
    "repair",
    "review",
)

PROVIDER_PRESETS: dict[str, dict[str, Any]] = {
    "openai": {
        "label": "OpenAI",
        "base_url": "https://api.openai.com/v1",
        "default_model": "gpt-4o-mini",
        "embedding_model": "text-embedding-3-small",
    },
    "openrouter": {
        "label": "OpenRouter",
        "base_url": "https://openrouter.ai/api/v1",
        "default_model": "openai/gpt-4o-mini",
        "embedding_model": "openai/text-embedding-3-small",
        "extra_headers": True,
    },
    "gemini": {
        "label": "Google Gemini (OpenAI-compatible)",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "default_model": "gemini-2.5-flash",
        "embedding_model": "text-embedding-004",
    },
    "groq": {
        "label": "Groq",
        "base_url": "https://api.groq.com/openai/v1",
        "default_model": "llama-3.3-70b-versatile",
    },
    "deepseek": {
        "label": "DeepSeek",
        "base_url": "https://api.deepseek.com/v1",
        "default_model": "deepseek-chat",
    },
    "together": {
        "label": "Together AI",
        "base_url": "https://api.together.xyz/v1",
        "default_model": "meta-llama/Llama-3.3-70B-Instruct-Turbo",
    },
    "ollama": {
        "label": "Ollama (local)",
        "base_url": "http://127.0.0.1:11434/v1",
        "default_model": "llama3.1",
    },
    "custom": {
        "label": "Custom OpenAI-compatible endpoint",
        "base_url": "",
        "default_model": "",
        "requires_base_url": True,
    },
}

_CACHE: dict[str, LLMProvider] = {}
_CACHE_LIMIT = 24


@dataclass
class LLMResolution:
    provider: LLMProvider
    source: str
    provider_name: str
    credential_id: str | None = None
    models: dict[str, str] = field(default_factory=dict)

    @property
    def using_byok(self) -> bool:
        return self.source in {"project", "user"}

    def as_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "provider": self.provider_name,
            "credential_id": self.credential_id,
            "models": dict(self.models),
        }


def preset_for(provider: str) -> dict[str, Any]:
    return PROVIDER_PRESETS.get((provider or "").strip().lower(), {})


def provider_presets() -> list[dict[str, Any]]:
    return [
        {
            "slug": slug,
            "label": str(preset.get("label") or slug),
            "base_url": str(preset.get("base_url") or ""),
            "default_model": str(preset.get("default_model") or ""),
            "supports_embeddings": bool(preset.get("embedding_model")),
            "requires_base_url": bool(preset.get("requires_base_url")),
        }
        for slug, preset in PROVIDER_PRESETS.items()
    ]


def resolve_models(credential: ProviderCredential) -> dict[str, str]:
    """Task -> model map for a credential (explicit overrides win)."""
    preset = preset_for(credential.provider)
    overrides = {
        str(key): str(value)
        for key, value in (credential.model_overrides or {}).items()
        if str(value).strip()
    }
    models = {key: value for key, value in overrides.items() if key in TASK_NAMES}
    embedding_override = overrides.get("embedding")
    if embedding_override:
        models["embedding"] = embedding_override

    default_model = str(preset.get("default_model") or "")
    if default_model:
        for task in TASK_NAMES:
            models.setdefault(task, default_model)
        embedding_model = str(preset.get("embedding_model") or "")
        if embedding_model and "embedding" not in models:
            models["embedding"] = embedding_model
    return models


def build_credential_provider(
    credential: ProviderCredential,
    settings: Settings | None = None,
    *,
    fallback: LLMProvider | None = None,
) -> LLMProvider:
    """Build a provider from a stored credential without leaking the key."""
    selected = settings or get_settings()
    slug = (credential.provider or "").strip().lower()
    preset = preset_for(slug)
    base_url = (credential.base_url or preset.get("base_url") or "").strip()
    if not base_url:
        raise LLMProviderError(
            "provider requires a base URL (choose a known preset or set one explicitly)"
        )
    try:
        api_key = decrypt_secret(credential.encrypted_api_key, selected)
    except SecretStoreError as exc:
        raise LLMProviderError(
            "stored provider key could not be decrypted; re-enter the key",
        ) from exc
    if not api_key:
        raise LLMProviderError("stored provider key is empty; re-enter the key")

    models = resolve_models(credential)
    chat_models = {key: value for key, value in models.items() if key != "embedding"}
    if not chat_models:
        raise LLMProviderError(
            "no model is configured for this provider; add a model override or choose a preset"
        )

    provider = OpenAICompatibleProvider(
        selected,
        api_key=api_key,
        base_url=base_url,
        extra_headers=(
            {"X-Title": "Reforge", "HTTP-Referer": selected.web_origin}
            if preset.get("extra_headers")
            else None
        ),
        model_overrides=models,
        provider_name=f"byok:{slug or 'custom'}",
    )
    embedding_model = models.get("embedding")
    if embedding_model or fallback is None:
        return provider
    # The upstream does not offer embeddings: keep chat on the user key and
    # embeddings on the server provider instead of failing analysis.
    return RoutedLLMProvider(
        default_provider=provider,
        planning_provider=provider,
        embedding_provider=fallback,
    )


async def _cached_provider(
    credential: ProviderCredential,
    settings: Settings,
    fallback: LLMProvider | None,
) -> LLMProvider:
    updated = credential.updated_at.isoformat() if credential.updated_at else ""
    cache_key = f"{credential.id}:{updated}:{credential.model_overrides}"
    cached = _CACHE.get(cache_key)
    if cached is not None:
        return cached
    provider = build_credential_provider(credential, settings, fallback=fallback)
    _CACHE[cache_key] = provider
    while len(_CACHE) > _CACHE_LIMIT:
        stale_key = next(iter(_CACHE))
        stale = _CACHE.pop(stale_key)
        try:
            await stale.aclose()
        except Exception:  # closing a stale HTTP client must never fail a request
            log.warning("byok_provider_close_failed", provider=cache_key)
    return provider


def _server_resolution(settings: Settings) -> LLMResolution:
    provider = get_llm_provider()
    return LLMResolution(
        provider=provider,
        source="server",
        provider_name=str(getattr(provider, "name", "server")),
        models={task: settings.model_for_task(task) for task in TASK_NAMES},
    )


async def resolve_llm_for_user(
    db: AsyncSession,
    user_id: str,
    *,
    project_id: str | None = None,
    settings: Settings | None = None,
) -> LLMResolution:
    """Resolve a credential for a user, preferring a project-scoped override."""
    selected = settings or get_settings()
    if selected.byok_enabled:
        statement = select(ProviderCredential).where(
            ProviderCredential.user_id == user_id,
            ProviderCredential.enabled.is_(True),
        )
        if project_id:
            statement = statement.where(
                or_(
                    ProviderCredential.scope == "user",
                    ProviderCredential.project_id == project_id,
                )
            )
        else:
            statement = statement.where(ProviderCredential.scope == "user")
        statement = statement.order_by(ProviderCredential.updated_at.desc())
        credentials = list((await db.execute(statement)).scalars().all())
        project_credential = next(
            (
                item
                for item in credentials
                if project_id and item.project_id == project_id
            ),
            None,
        )
        credential = project_credential or next(
            (item for item in credentials if item.scope == "user"), None
        )
        if credential is not None:
            fallback = None
            if selected.byok_allow_server_fallback:
                try:
                    fallback = get_llm_provider()
                except LLMProviderError:
                    fallback = None
            try:
                provider = await _cached_provider(credential, selected, fallback)
            except LLMProviderError as exc:
                log.warning(
                    "byok_provider_unavailable",
                    credential_id=credential.id,
                    provider=credential.provider,
                    error=str(exc),
                )
            else:
                return LLMResolution(
                    provider=provider,
                    source="project" if credential.project_id else "user",
                    provider_name=f"byok:{credential.provider}",
                    credential_id=credential.id,
                    models=resolve_models(credential),
                )
    if not selected.byok_allow_server_fallback:
        raise LLMProviderError(
            "no personal provider key is configured and server fallback is disabled; "
            "add a key under Settings → Provider keys"
        )
    return _server_resolution(selected)


async def resolve_llm_for_project(
    db: AsyncSession, project: Project, *, settings: Settings | None = None
) -> LLMResolution:
    return await resolve_llm_for_user(
        db, project.owner_id, project_id=project.id, settings=settings
    )


async def list_credentials(
    db: AsyncSession, user_id: str, *, project_id: str | None = None
) -> list[ProviderCredential]:
    statement = select(ProviderCredential).where(ProviderCredential.user_id == user_id)
    if project_id:
        statement = statement.where(ProviderCredential.project_id == project_id)
    statement = statement.order_by(ProviderCredential.created_at.desc())
    return list((await db.execute(statement)).scalars().all())


async def test_credential(
    credential: ProviderCredential, settings: Settings | None = None
) -> tuple[bool, int, str | None]:
    """Make one tiny call to prove the key and endpoint actually work."""
    selected = settings or get_settings()
    started = time.perf_counter()
    provider: LLMProvider | None = None
    try:
        provider = build_credential_provider(credential, selected)
        await provider.complete_json(
            task="planning",
            system="You are a connectivity probe. Reply with a single JSON object.",
            user='Reply exactly with {"ok": true}.',
            max_tokens=16,
        )
        latency = int((time.perf_counter() - started) * 1000)
        return True, latency, None
    except LLMProviderError as exc:
        latency = int((time.perf_counter() - started) * 1000)
        return False, latency, str(exc)[:400]
    except Exception as exc:  # provider SDKs raise many transport errors
        latency = int((time.perf_counter() - started) * 1000)
        return False, latency, f"{type(exc).__name__}: {str(exc)[:300]}"
    finally:
        if provider is not None:
            try:
                await provider.aclose()
            except Exception:
                pass


def reset_byok_cache() -> None:
    _CACHE.clear()
