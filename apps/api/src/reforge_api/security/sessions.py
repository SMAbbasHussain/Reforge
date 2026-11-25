"""Opaque session cookies; only token hashes are persisted (docs 16.3)."""

from __future__ import annotations

import hashlib
import secrets
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from reforge_api.domain.models import AuthSession, User
from reforge_api.settings import get_settings
from reforge_api.shared.ids import new_id
from reforge_api.shared.time import ensure_aware, utcnow


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


async def create_session(db: AsyncSession, user_id: str) -> str:
    settings = get_settings()
    token = secrets.token_urlsafe(32)
    session = AuthSession(
        id=new_id("ses"),
        user_id=user_id,
        token_hash=_digest(token),
        expires_at=utcnow() + timedelta(hours=settings.session_ttl_hours),
    )
    db.add(session)
    await db.flush()
    return token


async def resolve_session(db: AsyncSession, token: str) -> User | None:
    if not token:
        return None
    result = await db.execute(
        select(AuthSession).where(AuthSession.token_hash == _digest(token))
    )
    session = result.scalar_one_or_none()
    if session is None or session.revoked_at is not None:
        return None
    if ensure_aware(session.expires_at) <= utcnow():
        return None
    user = await db.get(User, session.user_id)
    if user is None or user.account_status != "active":
        return None
    return user


async def revoke_session(db: AsyncSession, token: str) -> None:
    result = await db.execute(
        select(AuthSession).where(AuthSession.token_hash == _digest(token))
    )
    session = result.scalar_one_or_none()
    if session is not None and session.revoked_at is None:
        session.revoked_at = utcnow()
        await db.flush()
