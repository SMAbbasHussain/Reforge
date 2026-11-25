"""Session authentication (docs 6.5 restrictions, 16.3)."""

from __future__ import annotations

from fastapi import APIRouter, Request, Response
from sqlalchemy import select

from reforge_api.api.deps import CurrentUser, SessionDep
from reforge_api.api.schemas import LoginRequest, MessageOut, RegisterRequest, UserOut
from reforge_api.domain.models import User
from reforge_api.security.passwords import hash_password, verify_password
from reforge_api.security.sessions import create_session, revoke_session
from reforge_api.settings import get_settings
from reforge_api.shared.errors import Conflict, Unauthorized
from reforge_api.shared.ids import new_id

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _set_cookie(response: Response, token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        settings.session_cookie_name,
        token,
        max_age=settings.session_ttl_hours * 3600,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        path="/",
    )


@router.post("/register", response_model=UserOut, status_code=201)
async def register(payload: RegisterRequest, response: Response, db: SessionDep) -> User:
    existing = (
        await db.execute(select(User).where(User.email == payload.email.lower()))
    ).scalar_one_or_none()
    if existing is not None:
        raise Conflict("an account with that email already exists")
    user = User(
        id=new_id("usr"),
        email=payload.email.lower(),
        password_hash=hash_password(payload.password),
        display_name=payload.display_name or payload.email.split("@")[0],
    )
    db.add(user)
    await db.flush()
    token = await create_session(db, user.id)
    await db.commit()
    _set_cookie(response, token)
    return user


@router.post("/login", response_model=UserOut)
async def login(payload: LoginRequest, response: Response, db: SessionDep) -> User:
    user = (
        await db.execute(select(User).where(User.email == payload.email.lower()))
    ).scalar_one_or_none()
    if user is None or not verify_password(payload.password, user.password_hash):
        raise Unauthorized("invalid email or password")
    if user.account_status != "active":
        raise Unauthorized("account is not active")
    token = await create_session(db, user.id)
    await db.commit()
    _set_cookie(response, token)
    return user


@router.post("/logout", response_model=MessageOut)
async def logout(request: Request, response: Response, db: SessionDep) -> MessageOut:
    settings = get_settings()
    token = request.cookies.get(settings.session_cookie_name, "")
    if token:
        await revoke_session(db, token)
        await db.commit()
    response.delete_cookie(settings.session_cookie_name, path="/")
    return MessageOut(message="signed out")


@router.get("/me", response_model=UserOut)
async def me(user: CurrentUser) -> User:
    return user
