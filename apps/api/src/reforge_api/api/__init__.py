"""API router aggregation."""

from fastapi import APIRouter

from reforge_api.api import (
    approvals,
    artifacts,
    auth,
    blueprints,
    builds,
    credentials,
    planning,
    projects,
    repositories,
)

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(projects.router)
api_router.include_router(planning.router)
api_router.include_router(blueprints.router)
api_router.include_router(approvals.router)
api_router.include_router(repositories.router)
api_router.include_router(credentials.router)
api_router.include_router(builds.router)
api_router.include_router(artifacts.router)

__all__ = ["api_router"]
