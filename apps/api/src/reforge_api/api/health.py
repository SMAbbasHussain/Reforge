"""Health probes (docs 21)."""

from __future__ import annotations

from fastapi import APIRouter, Response
from reforge_observability import metrics

from reforge_api.db import check_database, check_redis
from reforge_api.settings import settings_dict

router = APIRouter(tags=["health"])


@router.get("/health")
@router.get("/health/live")
@router.get("/api/health")
@router.get("/api/health/live")
async def liveness() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/health/metrics")
@router.get("/api/health/metrics")
async def metrics_snapshot() -> dict[str, object]:
    """Per-process counters and timings; scrape each worker and forward them."""
    return metrics.snapshot()


# `/health/ready` is the canonical probe. The `/ready` and `/api/ready` aliases
# exist so the same check can be called directly, through the web app's `/api`
# rewrite, and by orchestrators that expect a bare `/ready` path.
@router.get("/health/ready")
@router.get("/ready")
@router.get("/api/ready")
@router.get("/api/health/ready")
async def readiness(response: Response) -> dict[str, object]:
    database = await check_database()
    redis = await check_redis()
    ready = database
    if not ready:
        response.status_code = 503
    return {
        "status": "ready" if ready else "degraded",
        "database": database,
        "redis": redis,
        "config": settings_dict(),
    }
