"""Bring-your-own-key provider credential endpoints."""

from __future__ import annotations

from fastapi import APIRouter
from sqlalchemy import select

from reforge_api.api.deps import CurrentUser, SessionDep
from reforge_api.api.schemas import (
    MessageOut,
    ProviderCredentialCreate,
    ProviderCredentialOut,
    ProviderPresetOut,
    ProviderStatusOut,
    ProviderTestResultOut,
)
from reforge_api.domain.models import ProviderCredential
from reforge_api.domain.projects import get_project
from reforge_api.providers.llm.byok import (
    list_credentials,
    preset_for,
    provider_presets,
    reset_byok_cache,
    resolve_llm_for_user,
    test_credential,
)
from reforge_api.security.secret_store import encrypt_secret, key_hint
from reforge_api.settings import get_settings
from reforge_api.shared.errors import NotFound, ValidationFailed
from reforge_api.shared.ids import new_id
from reforge_api.shared.time import utcnow

router = APIRouter(prefix="/api", tags=["providers"])


def _serialize(credential: ProviderCredential) -> ProviderCredentialOut:
    return ProviderCredentialOut(
        id=credential.id,
        provider=credential.provider,
        label=credential.label,
        scope=credential.scope,
        project_id=credential.project_id,
        base_url=credential.base_url,
        models=dict(credential.model_overrides or {}),
        key_hint=credential.key_hint,
        enabled=credential.enabled,
        last_tested_at=credential.last_tested_at,
        last_test_status=credential.last_test_status,
        last_test_error=credential.last_test_error,
        created_at=credential.created_at,
        updated_at=credential.updated_at,
    )


@router.get("/provider-keys", response_model=list[ProviderCredentialOut])
async def list_provider_keys(
    db: SessionDep, user: CurrentUser, project_id: str | None = None
):
    return [_serialize(item) for item in await list_credentials(db, user.id, project_id=project_id)]


@router.get("/provider-keys/status", response_model=ProviderStatusOut)
async def provider_status(db: SessionDep, user: CurrentUser, project_id: str | None = None):
    settings = get_settings()
    if project_id:
        await get_project(db, project_id, user.id)
    resolution = await resolve_llm_for_user(
        db, user.id, project_id=project_id, settings=settings
    )
    credentials = await list_credentials(db, user.id)
    return ProviderStatusOut(
        byok_enabled=settings.byok_enabled,
        server_fallback_allowed=settings.byok_allow_server_fallback,
        active_source=resolution.source,
        active_provider=resolution.provider_name,
        active_models=resolution.models,
        credential_id=resolution.credential_id,
        credentials=[_serialize(item) for item in credentials],
        presets=[ProviderPresetOut(**preset) for preset in provider_presets()],
    )


@router.post("/provider-keys", response_model=ProviderCredentialOut)
async def save_provider_key(
    payload: ProviderCredentialCreate, db: SessionDep, user: CurrentUser
):
    if not get_settings().byok_enabled:
        raise ValidationFailed("bring-your-own-key providers are disabled on this deployment")
    provider = payload.provider.strip().lower()
    preset = preset_for(provider)
    if not preset:
        supported = ", ".join(str(preset["slug"]) for preset in provider_presets())
        raise ValidationFailed(
            f"unsupported provider '{provider}'; choose one of {supported}"
        )
    base_url = (payload.base_url or preset.get("base_url") or "").strip()
    if not base_url:
        raise ValidationFailed("this provider requires an explicit base URL")
    if not base_url.startswith(("https://", "http://")):
        raise ValidationFailed("base URL must start with http:// or https://")
    if payload.project_id:
        await get_project(db, payload.project_id, user.id)

    scope = "project" if payload.project_id else "user"
    scope_key = f"project:{payload.project_id}" if payload.project_id else "user"
    existing = (
        await db.execute(
            select(ProviderCredential).where(
                ProviderCredential.user_id == user.id,
                ProviderCredential.provider == provider,
                ProviderCredential.scope_key == scope_key,
            )
        )
    ).scalar_one_or_none()

    encrypted = encrypt_secret(payload.api_key.strip())
    models = {
        str(key): str(value).strip()
        for key, value in payload.models.items()
        if str(value).strip()
    }
    if existing is None:
        existing = ProviderCredential(
            id=new_id("pck"),
            user_id=user.id,
            scope=scope,
            scope_key=scope_key,
            project_id=payload.project_id,
            provider=provider,
            label=(payload.label or preset.get("label") or provider)[:120],
            encrypted_api_key=encrypted,
            key_hint=key_hint(payload.api_key),
            base_url=base_url,
            model_overrides=models,
            enabled=payload.enabled,
        )
        db.add(existing)
    else:
        existing.label = (payload.label or existing.label or provider)[:120]
        existing.encrypted_api_key = encrypted
        existing.key_hint = key_hint(payload.api_key)
        existing.base_url = base_url
        existing.model_overrides = models
        existing.enabled = payload.enabled
        existing.updated_at = utcnow()
    await db.flush()
    reset_byok_cache()
    await db.commit()
    return _serialize(existing)


@router.delete("/provider-keys/{credential_id}", response_model=MessageOut)
async def delete_provider_key(credential_id: str, db: SessionDep, user: CurrentUser):
    credential = await db.get(ProviderCredential, credential_id)
    if credential is None or credential.user_id != user.id:
        raise NotFound(f"provider key {credential_id} does not exist")
    await db.delete(credential)
    await db.flush()
    reset_byok_cache()
    await db.commit()
    return MessageOut(message="provider key deleted")


@router.post("/provider-keys/{credential_id}/test", response_model=ProviderTestResultOut)
async def test_provider_key(credential_id: str, db: SessionDep, user: CurrentUser):
    credential = await db.get(ProviderCredential, credential_id)
    if credential is None or credential.user_id != user.id:
        raise NotFound(f"provider key {credential_id} does not exist")
    ok, latency_ms, error = await test_credential(credential)
    credential.last_tested_at = utcnow()
    credential.last_test_status = "ok" if ok else "failed"
    credential.last_test_error = error
    await db.flush()
    await db.commit()
    return ProviderTestResultOut(
        ok=ok, provider=credential.provider, latency_ms=latency_ms, error=error
    )
