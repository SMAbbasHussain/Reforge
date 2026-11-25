"""Durable artifacts in object storage (docs 5.13, 19.3)."""

from __future__ import annotations

import json
from typing import Any

from reforge_provenance import sha256_bytes
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from reforge_api.domain.models import Artifact
from reforge_api.events.bus import publish
from reforge_api.events.types import EventType
from reforge_api.providers.storage import get_artifact_store
from reforge_api.shared.errors import NotFound
from reforge_api.shared.ids import new_id


async def put_artifact(
    db: AsyncSession,
    *,
    project_id: str,
    kind: str,
    data: bytes | str | dict[str, Any] | list[Any],
    build_id: str | None = None,
    metadata: dict[str, Any] | None = None,
    created_by_task_id: str | None = None,
    extension: str = "json",
    emit_event: bool = True,
) -> Artifact:
    if isinstance(data, (dict, list)):
        payload = json.dumps(data, indent=2, default=str).encode("utf-8")
        content_type = "application/json"
    elif isinstance(data, str):
        payload = data.encode("utf-8")
        content_type = "text/plain"
    else:
        payload = data
        content_type = "application/octet-stream"

    digest = sha256_bytes(payload)
    key = f"{project_id}/{kind}/{digest[:16]}.{extension}"
    store = get_artifact_store()
    location = await store.put_bytes(key, payload, content_type=content_type)

    artifact = Artifact(
        id=new_id("art"),
        project_id=project_id,
        build_id=build_id,
        kind=kind,
        storage_location=location,
        content_digest=digest,
        size_bytes=len(payload),
        metadata_json=metadata or {},
        created_by_task_id=created_by_task_id,
    )
    db.add(artifact)
    await db.flush()
    if emit_event:
        await publish(
            db,
            project_id=project_id,
            event_type=EventType.ARTIFACT_CREATED,
            payload={"artifact_id": artifact.id, "kind": kind, "digest": digest},
            build_id=build_id,
        )
    return artifact


async def get_artifact(db: AsyncSession, artifact_id: str) -> Artifact:
    artifact = await db.get(Artifact, artifact_id)
    if artifact is None:
        raise NotFound(f"artifact {artifact_id} does not exist")
    return artifact


async def read_artifact(artifact: Artifact) -> bytes:
    store = get_artifact_store()
    key = artifact.storage_location
    if key.startswith("s3://"):
        key = key.split("/", 3)[-1]
    elif "/objects/" in key.replace("\\", "/"):
        key = key.replace("\\", "/").split("/objects/", 1)[1]
    else:
        key = key.replace("\\", "/").rsplit(f"{artifact.project_id}/", 1)[-1]
        key = f"{artifact.project_id}/{key}"
    return await store.get_bytes(key)


async def list_artifacts(
    db: AsyncSession,
    project_id: str,
    *,
    build_id: str | None = None,
    kind: str | None = None,
) -> list[Artifact]:
    statement = select(Artifact).where(Artifact.project_id == project_id)
    if build_id is not None:
        statement = statement.where(Artifact.build_id == build_id)
    if kind is not None:
        statement = statement.where(Artifact.kind == kind)
    statement = statement.order_by(Artifact.created_at.desc())
    return list((await db.execute(statement)).scalars().all())
