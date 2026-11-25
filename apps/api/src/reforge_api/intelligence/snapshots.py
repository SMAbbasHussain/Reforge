"""Immutable, commit-pinned repository snapshots (docs 9.1, 9.2, 8.3).

Snapshots are content addressed: the tar archive is stored by digest and the
commit SHA is recorded, so nothing ever references a moving branch name.
"""

from __future__ import annotations

import io
import shutil
import tarfile
from pathlib import Path

from reforge_observability import get_logger
from reforge_provenance import sha256_tree_digest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from reforge_api.domain.models import Project, Repository, RepositorySnapshot
from reforge_api.events.bus import publish
from reforge_api.events.types import EventType
from reforge_api.execution.git_ops import (
    GitError,
    clone_repository,
    validate_relative_path,
    working_tree_digest,
)
from reforge_api.providers.github import FixtureRepositoryProvider, RepositoryProvider
from reforge_api.providers.storage import get_artifact_store
from reforge_api.security.policies import assert_operation_allowed
from reforge_api.settings import get_settings
from reforge_api.shared.errors import ReforgeError
from reforge_api.shared.ids import new_id

log = get_logger(__name__)

EXCLUDED_DIRS = {".git", ".reforge.json"}
MAX_FILE_BYTES = 2_000_000


def _excluded(relative: Path) -> bool:
    return any(part in EXCLUDED_DIRS for part in relative.parts)


def _build_archive(staging: Path, files: list[str]) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        for relative in files:
            path = staging / relative
            info = tarfile.TarInfo(relative)
            data = path.read_bytes()
            info.size = len(data)
            info.mtime = 0
            info.mode = 0o644
            tar.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


async def read_snapshot_files(snapshot: RepositorySnapshot) -> dict[str, bytes]:
    """Extract an immutable snapshot archive into memory with path validation."""
    store = get_artifact_store()
    raw = await store.get_bytes(snapshot.snapshot_location)
    files: dict[str, bytes] = {}
    with tarfile.open(fileobj=io.BytesIO(raw), mode="r:gz") as tar:
        for member in tar.getmembers():
            if not member.isfile():
                continue
            name = validate_relative_path(member.name)
            handle = tar.extractfile(member)
            if handle is None:
                continue
            files[name] = handle.read()
    return files


async def acquire_snapshot(
    db: AsyncSession,
    *,
    project: Project,
    repository: Repository,
    provider: RepositoryProvider,
    force: bool = False,
) -> RepositorySnapshot:
    assert_operation_allowed("clone")
    settings = get_settings()

    commit = await provider.get_commit(
        repository.provider_repository_id, repository.default_branch, db=db
    )
    if not commit.sha:
        raise ReforgeError(f"cannot resolve commit for {repository.canonical_url}", code="commit_missing")

    store = get_artifact_store()
    existing = (
        await db.execute(
            select(RepositorySnapshot).where(
                RepositorySnapshot.repository_id == repository.id,
                RepositorySnapshot.commit_sha == commit.sha,
            )
        )
    ).scalar_one_or_none()
    if existing is not None and existing.cache_status in {"cached", "pinned"} and not force:
        # The row is only reusable while its archive is actually readable; a
        # different DATA_DIR (host vs container) or a pruned bucket would
        # otherwise fail every later extraction with a missing snapshot.
        if await store.exists(existing.snapshot_location):
            return existing
        log.warning(
            "snapshot_cache_miss",
            repository=repository.canonical_url,
            location=existing.snapshot_location,
        )

    staging = (settings.workspace_dir / "acquisition" / repository.id / commit.sha).resolve()
    if staging.exists():
        shutil.rmtree(staging, ignore_errors=True)
    staging.parent.mkdir(parents=True, exist_ok=True)

    if isinstance(provider, FixtureRepositoryProvider):
        source = provider.directory_for(repository.provider_repository_id)
        shutil.copytree(source, staging, ignore=shutil.ignore_patterns(".git", ".reforge.json"))
    else:
        try:
            await clone_repository(repository.canonical_url, staging, commit_sha=commit.sha)
        except GitError as exc:
            raise ReforgeError(
                f"cannot acquire repository {repository.canonical_url}: {exc}", code="acquisition_failed"
            ) from exc

    files: list[str] = []
    total_bytes = 0
    for path in sorted(staging.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(staging)
        if _excluded(relative):
            continue
        if path.is_symlink():
            raise ReforgeError(
                f"snapshot contains a symlink: {relative.as_posix()}", code="unsafe_snapshot"
            )
        size = path.stat().st_size
        if size > MAX_FILE_BYTES:
            continue
        total_bytes += size
        if total_bytes > settings.max_repository_bytes:
            raise ReforgeError(
                "repository exceeds the configured size limit", code="snapshot_too_large"
            )
        files.append(relative.as_posix())
        if len(files) > settings.max_repository_files:
            raise ReforgeError(
                "repository exceeds the configured file limit", code="snapshot_too_many_files"
            )

    digest = sha256_tree_digest([(relative, str((staging / relative).stat().st_size)) for relative in files])
    tree_digest = await working_tree_digest(staging)
    archive = _build_archive(staging, files)
    key = f"snapshots/{repository.id}/{tree_digest[:24]}.tar.gz"
    await store.put_bytes(key, archive, content_type="application/gzip")
    shutil.rmtree(staging, ignore_errors=True)

    if existing is not None:
        existing.cache_status = "cached"
        existing.archive_digest = digest
        existing.snapshot_location = key
        existing.file_count = len(files)
        existing.source_size = total_bytes
        await db.flush()
        return existing

    snapshot = RepositorySnapshot(
        id=new_id("snp"),
        repository_id=repository.id,
        commit_sha=commit.sha,
        tree_sha=commit.tree_sha,
        archive_digest=digest,
        snapshot_location=key,
        source_size=total_bytes,
        file_count=len(files),
        cache_status="cached",
    )
    db.add(snapshot)
    await db.flush()
    await publish(
        db,
        project_id=project.id,
        event_type=EventType.REPOSITORY_CLONED,
        payload={
            "repository": repository.canonical_url,
            "commit_sha": commit.sha,
            "file_count": len(files),
            "snapshot_id": snapshot.id,
        },
    )
    log.info(
        "snapshot_acquired",
        repository=repository.canonical_url,
        commit=commit.sha,
        files=len(files),
    )
    return snapshot
