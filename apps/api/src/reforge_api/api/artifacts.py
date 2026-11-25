"""Artifact access (docs 5.13, 23.1)."""

from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import Response

from reforge_api.api.deps import CurrentUser, OwnedArtifact, SessionDep
from reforge_api.api.schemas import ArtifactOut
from reforge_api.domain.artifacts import read_artifact

router = APIRouter(prefix="/api", tags=["artifacts"])


@router.get("/artifacts/{artifact_id}", response_model=ArtifactOut)
async def get_artifact(artifact: OwnedArtifact, db: SessionDep, user: CurrentUser):
    return artifact


@router.get("/artifacts/{artifact_id}/content")
async def download_artifact(artifact: OwnedArtifact, db: SessionDep, user: CurrentUser):
    payload = await read_artifact(artifact)
    extension = artifact.storage_location.rsplit(".", 1)[-1].lower()
    media_type = {
        "json": "application/json",
        "zip": "application/zip",
        "md": "text/markdown",
        "txt": "text/plain",
    }.get(extension, "application/octet-stream")
    filename = f"{artifact.kind}-{artifact.id}.{extension or 'bin'}"
    return Response(
        content=payload,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
