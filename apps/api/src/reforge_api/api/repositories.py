"""Repository intelligence endpoints (docs 17.1, 8.2)."""

from __future__ import annotations

from fastapi import APIRouter
from sqlalchemy import select

from reforge_api.api.deps import CurrentUser, SessionDep
from reforge_api.api.schemas import AnalysisOut, RepositoryOut, SearchRetrievalRequest, SnapshotOut
from reforge_api.domain.models import Repository, RepositoryAnalysis, RepositorySnapshot
from reforge_api.intelligence.retrieval import hybrid_search
from reforge_api.providers.llm.byok import resolve_llm_for_user
from reforge_api.shared.errors import NotFound

router = APIRouter(prefix="/api", tags=["repositories"])


@router.get("/repositories/{repository_id}", response_model=RepositoryOut)
async def get_repository(repository_id: str, db: SessionDep, user: CurrentUser):
    repository = await db.get(Repository, repository_id)
    if repository is None:
        raise NotFound(f"repository {repository_id} does not exist")
    return repository


@router.get("/repositories/{repository_id}/snapshots", response_model=list[SnapshotOut])
async def list_snapshots(repository_id: str, db: SessionDep, user: CurrentUser):
    statement = (
        select(RepositorySnapshot)
        .where(RepositorySnapshot.repository_id == repository_id)
        .order_by(RepositorySnapshot.captured_at.desc())
    )
    return list((await db.execute(statement)).scalars().all())


@router.get("/repositories/{repository_id}/analysis", response_model=AnalysisOut)
async def latest_repository_analysis(repository_id: str, db: SessionDep, user: CurrentUser):
    snapshot = (
        await db.execute(
            select(RepositorySnapshot)
            .where(RepositorySnapshot.repository_id == repository_id)
            .order_by(RepositorySnapshot.captured_at.desc())
        )
    ).scalars().first()
    if snapshot is None:
        raise NotFound("repository has no captured snapshot")
    analysis = (
        await db.execute(
            select(RepositoryAnalysis)
            .where(RepositoryAnalysis.snapshot_id == snapshot.id)
            .order_by(RepositoryAnalysis.created_at.desc())
        )
    ).scalars().first()
    if analysis is None:
        raise NotFound("snapshot has not been analysed yet")
    return analysis


@router.post("/retrieval/search")
async def search(payload: SearchRetrievalRequest, db: SessionDep, user: CurrentUser):
    resolution = await resolve_llm_for_user(db, user.id)
    hits = await hybrid_search(
        db,
        query=payload.query,
        snapshot_ids=[payload.snapshot_id] if payload.snapshot_id else None,
        limit=max(1, min(payload.limit, 50)),
        llm=resolution.provider,
    )
    return {"query": payload.query, "hits": [hit.as_dict() for hit in hits]}
