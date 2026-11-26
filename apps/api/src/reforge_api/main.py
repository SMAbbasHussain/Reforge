"""Reforge control-plane application."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from reforge_observability import (
    bind_context,
    clear_context,
    configure_logging,
    current_correlation_id,
    get_logger,
    new_correlation_id,
    set_correlation_id,
)

from reforge_api.api import api_router
from reforge_api.api import health as health_module
from reforge_api.events.sse import mark_sse_shutdown, reset_sse_shutdown
from reforge_api.settings import get_settings
from reforge_api.shared.errors import ReforgeError

log = get_logger(__name__)


def error_envelope(
    *, code: str, message: str, status_code: int, details: dict | None = None, request_id: str = ""
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={
            "error": {
                "code": code,
                "message": message,
                "details": details or {},
                "request_id": request_id or current_correlation_id(),
            }
        },
    )


async def _recover_interrupted_builds() -> None:
    """Self-recovery on startup: mark builds orphaned by a process restart as paused."""
    try:
        from sqlalchemy import select

        from reforge_api.db import session_scope
        from reforge_api.domain.enums import BuildStatus
        from reforge_api.domain.models import Build

        async with session_scope() as session:
            orphans = (
                await session.execute(
                    select(Build).where(Build.status == BuildStatus.RUNNING.value)
                )
            ).scalars().all()
            for orphan in orphans:
                orphan.status = BuildStatus.PAUSED.value
                orphan.failure_summary = (
                    "interrupted by server restart — click Resume or Retry to continue from this stage"
                )
            if orphans:
                await session.commit()
                log.info("recovered_interrupted_builds", count=len(orphans))
    except Exception as exc:
        log.warning("interrupted_build_recovery_skipped", error=str(exc))


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    reset_sse_shutdown()
    settings = get_settings()
    configure_logging(json_output=settings.log_json, level=settings.log_level)
    settings.ensure_directories()
    await _recover_interrupted_builds()
    log.info("reforge_started", env=settings.env, sandbox=settings.sandbox_mode)
    yield
    mark_sse_shutdown()
    log.info("reforge_stopped")


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="Reforge",
        version="0.1.0",
        description=(
            "Reforge builds applications by discovering, extracting, adapting and "
            "integrating existing open-source implementations."
        ),
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.web_origin, "http://127.0.0.1:3000", "http://localhost:3000"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID"],
    )

    @app.middleware("http")
    async def correlation_middleware(request: Request, call_next):
        request_id = request.headers.get("x-request-id") or new_correlation_id()
        set_correlation_id(request_id)
        bind_context(path=request.url.path, method=request.method)
        try:
            response = await call_next(request)
        finally:
            pass
        response.headers["X-Request-ID"] = request_id
        clear_context()
        return response

    @app.exception_handler(ReforgeError)
    async def reforge_error_handler(request: Request, exc: ReforgeError) -> JSONResponse:
        log.warning("request_failed", code=exc.code, message=exc.message, status=exc.status_code)
        return error_envelope(
            code=exc.code,
            message=exc.message,
            status_code=exc.status_code,
            details=exc.details,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
        return error_envelope(
            code="validation_failed",
            message="request payload is invalid",
            status_code=422,
            details={"errors": exc.errors()},
        )

    @app.exception_handler(Exception)
    async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
        log.error("unhandled_error", error=str(exc), path=request.url.path)
        return error_envelope(
            code="internal_error",
            message="an unexpected error occurred",
            status_code=500,
        )

    app.include_router(health_module.router)
    app.include_router(api_router)
    return app


app = create_app()
