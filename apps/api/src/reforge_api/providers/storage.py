"""Immutable object storage for snapshots, artifacts and reports (docs 19.3)."""

from __future__ import annotations

import asyncio
import shutil
from pathlib import Path
from typing import Protocol

from reforge_observability import get_logger

from reforge_api.settings import Settings, get_settings

log = get_logger(__name__)


class ArtifactStore(Protocol):
    backend: str

    async def put_bytes(self, key: str, data: bytes, *, content_type: str = "application/octet-stream") -> str:
        ...

    async def get_bytes(self, key: str) -> bytes:
        ...

    async def exists(self, key: str) -> bool:
        ...

    async def delete_prefix(self, prefix: str) -> int:
        ...


class LocalArtifactStore:
    """Content-addressed local store used for development and tests."""

    backend = "local"

    def __init__(self, root: Path) -> None:
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        safe = Path(key)
        if safe.is_absolute() or ".." in safe.parts:
            raise ValueError(f"unsafe object key: {key}")
        return self.root / safe

    async def put_bytes(
        self, key: str, data: bytes, *, content_type: str = "application/octet-stream"
    ) -> str:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        await asyncio.to_thread(path.write_bytes, data)
        return path.as_posix()

    async def get_bytes(self, key: str) -> bytes:
        path = self._path(key)
        if not path.exists():
            raise FileNotFoundError(key)
        return await asyncio.to_thread(path.read_bytes)

    async def exists(self, key: str) -> bool:
        return self._path(key).exists()

    async def delete_prefix(self, prefix: str) -> int:
        target = self._path(prefix.strip("/"))
        if target.resolve() == self.root.resolve():
            raise ValueError("refusing to delete entire artifact root")
        if not target.exists():
            return 0
        if target.is_file():
            await asyncio.to_thread(target.unlink, True)
            return 1
        count = sum(1 for p in target.rglob("*") if p.is_file())
        await asyncio.to_thread(shutil.rmtree, target, True)
        return count


class S3ArtifactStore:
    """S3-compatible store (MinIO locally, any managed bucket when hosted)."""

    backend = "s3"

    def __init__(self, settings: Settings) -> None:
        import boto3  # imported lazily so tests never need it

        self._bucket = settings.s3_bucket
        self._client = boto3.client(
            "s3",
            endpoint_url=settings.s3_endpoint_url,
            aws_access_key_id=settings.s3_access_key_id,
            aws_secret_access_key=settings.s3_secret_access_key,
            region_name=settings.s3_region,
        )
        self._ensure_bucket()

    def _ensure_bucket(self) -> None:
        try:
            self._client.head_bucket(Bucket=self._bucket)
        except Exception:
            try:
                self._client.create_bucket(Bucket=self._bucket)
            except Exception as exc:  # pragma: no cover - depends on environment
                log.warning("s3_bucket_unavailable", bucket=self._bucket, error=str(exc))

    async def put_bytes(
        self, key: str, data: bytes, *, content_type: str = "application/octet-stream"
    ) -> str:
        await asyncio.to_thread(
            self._client.put_object,
            Bucket=self._bucket,
            Key=key,
            Body=data,
            ContentType=content_type,
        )
        return f"s3://{self._bucket}/{key}"

    async def get_bytes(self, key: str) -> bytes:
        def _read() -> bytes:
            response = self._client.get_object(Bucket=self._bucket, Key=key)
            return response["Body"].read()

        return await asyncio.to_thread(_read)

    async def exists(self, key: str) -> bool:
        def _head() -> bool:
            try:
                self._client.head_object(Bucket=self._bucket, Key=key)
                return True
            except Exception:
                return False

        return await asyncio.to_thread(_head)

    async def delete_prefix(self, prefix: str) -> int:
        cleaned = prefix.strip("/")
        if not cleaned:
            raise ValueError("refusing to delete empty prefix")

        def _delete_all() -> int:
            deleted = 0
            paginator = self._client.get_paginator("list_objects_v2")
            for page in paginator.paginate(Bucket=self._bucket, Prefix=f"{cleaned}/"):
                objects = [{"Key": item["Key"]} for item in page.get("Contents", [])]
                if not objects:
                    continue
                self._client.delete_objects(Bucket=self._bucket, Delete={"Objects": objects})
                deleted += len(objects)
            return deleted

        return await asyncio.to_thread(_delete_all)


_store: ArtifactStore | None = None


def get_artifact_store() -> ArtifactStore:
    global _store
    if _store is not None:
        return _store
    settings = get_settings()
    if settings.storage_backend == "s3":
        try:
            _store = S3ArtifactStore(settings)
        except Exception as exc:  # pragma: no cover - environment dependent
            log.warning("s3_store_fallback_to_local", error=str(exc))
            _store = LocalArtifactStore(settings.data_dir / "objects")
    else:
        _store = LocalArtifactStore(settings.data_dir / "objects")
    return _store


def reset_artifact_store() -> None:
    global _store
    _store = None
