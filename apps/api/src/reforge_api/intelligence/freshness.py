"""Cache freshness and eviction (docs 8.3, 8.5).

Cached intelligence accelerates discovery but is never treated as authoritative:
snapshots are revalidated against the upstream head before reuse.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from reforge_observability import get_logger
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from reforge_api.domain.models import (
    CandidateEvaluation,
    IntegrationComponent,
    Repository,
    RepositoryAnalysis,
    RepositorySnapshot,
)
from reforge_api.providers.github import RepositoryProvider
from reforge_api.shared.time import ensure_aware, utcnow

log = get_logger(__name__)


def cache_is_fresh(timestamp: datetime | None, ttl: timedelta = timedelta(hours=6)) -> bool:
    if timestamp is None:
        return False
    return ensure_aware(timestamp) + ttl > utcnow()


async def revalidate_snapshot(
    db: AsyncSession,
    *,
    provider: RepositoryProvider,
    repository: Repository,
    snapshot: RepositorySnapshot | None = None,
) -> dict[str, object]:
    """Compare the pinned snapshot with the upstream head without mutating it."""
    commit = await provider.get_commit(
        repository.provider_repository_id, repository.default_branch, db=db
    )
    repository.last_metadata_sync_at = utcnow()
    fresh = snapshot is None or snapshot.commit_sha == commit.sha
    if snapshot is not None and not fresh:
        snapshot.cache_status = "stale"
    await db.flush()
    return {
        "fresh": fresh,
        "head_sha": commit.sha,
        "snapshot_sha": snapshot.commit_sha if snapshot else None,
    }


async def evict_snapshots(db: AsyncSession, *, older_than_days: int = 90) -> int:
    """Remove unreferenced snapshot rows and keep analysis/provenance records."""
    cutoff = utcnow() - timedelta(days=older_than_days)
    referenced = select(IntegrationComponent.snapshot_id).where(
        IntegrationComponent.snapshot_id.is_not(None)
    )
    candidates = (
        await db.execute(
            select(RepositorySnapshot).where(
                RepositorySnapshot.cache_status != "pinned",
                RepositorySnapshot.captured_at < cutoff,
                RepositorySnapshot.id.not_in(referenced),
            )
        )
    ).scalars().all()
    removed = 0
    for snapshot in candidates:
        analyses = (
            await db.execute(
                select(func.count(RepositoryAnalysis.id)).where(
                    RepositoryAnalysis.snapshot_id == snapshot.id
                )
            )
        ).scalar_one()
        evaluations = (
            await db.execute(
                select(func.count(CandidateEvaluation.id)).where(
                    CandidateEvaluation.snapshot_id == snapshot.id
                )
            )
        ).scalar_one()
        if analyses or evaluations:
            snapshot.cache_status = "retained"
            continue
        await db.delete(snapshot)
        removed += 1
    await db.flush()
    log.info("snapshot_eviction", removed=removed)
    return removed
