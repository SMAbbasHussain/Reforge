"""Repository discovery provider (docs 7.1-7.6, 9).

`GitHubProvider` is the production adapter with conditional requests, a
persistent metadata cache, rate-limit backoff and a provider call log.
`FixtureRepositoryProvider` implements the same contract over local fixture
repositories so discovery, analysis and extraction are testable offline.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import time
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from typing import Any, Protocol, runtime_checkable
from urllib.parse import urlparse

import httpx
from reforge_observability import get_logger
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from reforge_api.domain.models import ProviderCall, ProviderResponse
from reforge_api.settings import Settings, get_settings
from reforge_api.shared.errors import ProviderError
from reforge_api.shared.ids import new_id
from reforge_api.shared.time import utcnow

log = get_logger(__name__)

CACHE_TTL = timedelta(hours=6)

_OWNER_REPO_RE = re.compile(r"^([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)$")


def parse_repository_url(url: str) -> tuple[str, str] | None:
    """Extract ``(owner, name)`` from a GitHub URL, ``owner/repo``, or fixture URL."""
    raw = (url or "").strip().rstrip("/")
    if not raw:
        return None
    direct = _OWNER_REPO_RE.match(raw)
    if direct:
        return direct.group(1), re.sub(r"\.git$", "", direct.group(2))
    candidate = raw if "://" in raw else f"https://{raw}"
    parsed = urlparse(candidate)
    parts = [part for part in parsed.path.split("/") if part]
    if len(parts) >= 2:
        owner = parts[0]
        name = re.sub(r"\.git$", "", parts[1])
        if owner and name:
            return owner, name
    return None


@dataclass
class RepositorySearchQuery:
    query: str
    language: str | None = None
    min_stars: int = 0
    sort: str = "stars"
    per_page: int = 20
    page: int = 1
    # Provider-neutral search scope hints; GitHub maps them to ``in:`` qualifiers.
    in_fields: tuple[str, ...] = ()
    topics: tuple[str, ...] = ()


@dataclass
class RepositoryMetadata:
    provider: str
    provider_repository_id: str
    owner: str
    name: str
    canonical_url: str
    description: str = ""
    default_branch: str = "main"
    visibility: str = "public"
    license_spdx: str | None = None
    stars: int = 0
    size_kb: int = 0
    archived: bool = False
    fork: bool = False
    parent_url: str | None = None
    pushed_at: str | None = None
    topics: list[str] = field(default_factory=list)
    language: str | None = None
    raw: dict[str, Any] = field(default_factory=dict)

    @property
    def full_name(self) -> str:
        return f"{self.owner}/{self.name}"


@dataclass
class CommitMetadata:
    sha: str
    tree_sha: str | None = None
    committed_at: str | None = None
    message: str = ""


@dataclass
class RepositoryTreeEntry:
    path: str
    type: str
    size: int = 0


@runtime_checkable
class RepositoryProvider(Protocol):
    name: str

    async def search_repositories(
        self, query: RepositorySearchQuery, *, db: AsyncSession | None = None, project_id: str | None = None
    ) -> list[RepositoryMetadata]:
        ...

    async def get_repository(
        self, repository_id: str, *, db: AsyncSession | None = None, project_id: str | None = None
    ) -> RepositoryMetadata:
        ...

    async def get_commit(
        self, repository_id: str, ref: str, *, db: AsyncSession | None = None
    ) -> CommitMetadata:
        ...

    async def get_tree(
        self, repository_id: str, commit_sha: str, *, db: AsyncSession | None = None
    ) -> list[RepositoryTreeEntry]:
        ...

    async def get_file(
        self, repository_id: str, commit_sha: str, path: str, *, db: AsyncSession | None = None
    ) -> str:
        ...


class GitHubProvider:
    name = "github"

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if self._settings.github_token:
            headers["Authorization"] = f"Bearer {self._settings.github_token}"
        self._client = httpx.AsyncClient(
            base_url=self._settings.github_api_base.rstrip("/"), headers=headers, timeout=12.0
        )

    def _require_token(self) -> None:
        if not self._settings.github_token:
            raise ProviderError(
                "GITHUB_TOKEN is not configured; repository discovery needs an authenticated token"
            )

    async def _cached(
        self, db: AsyncSession | None, cache_key: str, *, allow_expired: bool = False
    ) -> tuple[dict[str, Any] | None, str | None]:
        if db is None:
            return None, None
        row = (
            await db.execute(select(ProviderResponse).where(ProviderResponse.cache_key == cache_key))
        ).scalar_one_or_none()
        if row is None:
            return None, None
        if allow_expired:
            row.fetched_at = utcnow()
            row.expires_at = utcnow() + CACHE_TTL
            await db.flush()
            return row.body, row.etag
        if row.expires_at is not None:
            expires = row.expires_at
            if expires.tzinfo is None:
                expires = expires.replace(tzinfo=utcnow().tzinfo)
            if expires > utcnow():
                return row.body, row.etag
        return None, row.etag

    async def _store_cache(
        self, db: AsyncSession | None, cache_key: str, body: dict[str, Any], etag: str | None
    ) -> None:
        if db is None:
            return
        row = (
            await db.execute(select(ProviderResponse).where(ProviderResponse.cache_key == cache_key))
        ).scalar_one_or_none()
        if row is None:
            row = ProviderResponse(id=new_id("pcr"), provider=self.name, cache_key=cache_key, body=body)
            db.add(row)
        row.body = body
        row.etag = etag
        row.fetched_at = utcnow()
        row.expires_at = utcnow() + CACHE_TTL
        await db.flush()

    async def _get(
        self,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        db: AsyncSession | None = None,
        project_id: str | None = None,
        use_cache: bool = True,
    ) -> dict[str, Any]:
        cache_key = hashlib.sha256(
            json.dumps({"path": path, "params": params or {}}, sort_keys=True).encode()
        ).hexdigest()
        if use_cache:
            cached, etag = await self._cached(db, cache_key)
            if cached is not None:
                return cached
        else:
            etag = None

        headers = {"If-None-Match": etag} if etag else {}
        started = time.perf_counter()
        response = await self._client.get(path, params=params, headers=headers)
        duration_ms = (time.perf_counter() - started) * 1000
        calls = 0
        while response.status_code in {403, 429} and calls < 2:
            remaining = response.headers.get("x-ratelimit-remaining")
            reset = response.headers.get("x-ratelimit-reset")
            wait = 1.0
            if reset and reset.isdigit():
                wait = min(max(int(reset) - int(time.time()), 1), 60)
            log.warning(
                "github_rate_limited",
                status=response.status_code,
                remaining=remaining,
                wait_seconds=wait,
            )
            if wait > 5:
                raise ProviderError(
                    "GitHub rate limit exhausted",
                    details={"reset_epoch": reset, "remaining": remaining},
                )
            await asyncio.sleep(wait)
            response = await self._client.get(path, params=params, headers=headers)
            calls += 1

        if response.status_code == 304:
            if etag:
                cached, _ = await self._cached(db, cache_key, allow_expired=True)
                if cached is not None:
                    return cached
            response = await self._client.get(path, params=params)
        if response.status_code >= 400:
            raise ProviderError(
                f"GitHub request failed with HTTP {response.status_code}",
                details={"path": path, "body": response.text[:300]},
            )

        body = response.json()
        await self._store_cache(db, cache_key, body if isinstance(body, dict) else {"items": body}, response.headers.get("etag"))
        if db is not None:
            db.add(
                ProviderCall(
                    id=new_id("pcl"),
                    provider=self.name,
                    endpoint=path,
                    status_code=response.status_code,
                    rate_limit_remaining=_int_or_none(response.headers.get("x-ratelimit-remaining")),
                    duration_ms=round(duration_ms, 2),
                    project_id=project_id,
                )
            )
            await db.flush()
        return body if isinstance(body, dict) else {"items": body}

    async def search_repositories(
        self, query: RepositorySearchQuery, *, db: AsyncSession | None = None, project_id: str | None = None
    ) -> list[RepositoryMetadata]:
        self._require_token()
        parts = [query.query]
        if query.language:
            parts.append(f"language:{query.language}")
        fields = [
            field
            for field in query.in_fields
            if field in {"name", "description", "readme", "topics"}
        ]
        if fields:
            parts.append(f"in:{','.join(fields)}")
        for topic in query.topics[:3]:
            cleaned = str(topic).strip().replace(" ", "-")
            if cleaned:
                parts.append(f"topic:{cleaned}")
        if query.min_stars:
            parts.append(f"stars:>={query.min_stars}")
        payload = await self._get(
            "/search/repositories",
            params={
                "q": " ".join(parts),
                "sort": query.sort,
                "order": "desc",
                "per_page": min(query.per_page, 50),
                "page": query.page,
            },
            db=db,
            project_id=project_id,
        )
        return [self._normalize(item) for item in payload.get("items", [])]

    async def get_repository(
        self, repository_id: str, *, db: AsyncSession | None = None, project_id: str | None = None
    ) -> RepositoryMetadata:
        self._require_token()
        payload = await self._get(f"/repositories/{repository_id}", db=db, project_id=project_id)
        return self._normalize(payload)

    async def get_repository_by_url(
        self, url: str, *, db: AsyncSession | None = None, project_id: str | None = None
    ) -> RepositoryMetadata:
        parsed = parse_repository_url(url)
        if parsed is None:
            raise ProviderError(f"invalid repository link: {url}")
        host = urlparse(url if "://" in url else f"https://{url}").netloc.lower()
        if host and host not in {"github.com", "www.github.com"} and "/" in url:
            if not _OWNER_REPO_RE.match(url.strip()):
                raise ProviderError(
                    f"only GitHub repository links are supported in live mode (got host '{host}')"
                )
        owner, name = parsed
        payload = await self._get(f"/repos/{owner}/{name}", db=db, project_id=project_id)
        return self._normalize(payload)

    async def get_commit(
        self, repository_id: str, ref: str, *, db: AsyncSession | None = None
    ) -> CommitMetadata:
        self._require_token()
        payload = await self._get(f"/repositories/{repository_id}/commits/{ref}", db=db)
        commit = payload.get("commit", {})
        return CommitMetadata(
            sha=payload.get("sha", ""),
            tree_sha=commit.get("tree", {}).get("sha"),
            committed_at=commit.get("committer", {}).get("date"),
            message=commit.get("message", ""),
        )

    async def get_tree(
        self, repository_id: str, commit_sha: str, *, db: AsyncSession | None = None
    ) -> list[RepositoryTreeEntry]:
        self._require_token()
        payload = await self._get(
            f"/repositories/{repository_id}/git/trees/{commit_sha}", params={"recursive": "1"}, db=db
        )
        return [
            RepositoryTreeEntry(path=item["path"], type=item.get("type", "blob"), size=item.get("size", 0))
            for item in payload.get("tree", [])
        ]

    async def get_file(
        self, repository_id: str, commit_sha: str, path: str, *, db: AsyncSession | None = None
    ) -> str:
        self._require_token()
        payload = await self._get(
            f"/repositories/{repository_id}/contents/{path}", params={"ref": commit_sha}, db=db
        )
        content = payload.get("content")
        if not content:
            return ""
        import base64

        return base64.b64decode(content).decode("utf-8", errors="replace")

    @staticmethod
    def _normalize(item: dict[str, Any]) -> RepositoryMetadata:
        owner = item.get("owner", {}).get("login", "") or item.get("full_name", "/").split("/")[0]
        license_info = item.get("license") or {}
        return RepositoryMetadata(
            provider="github",
            provider_repository_id=str(item.get("id", "")),
            owner=owner,
            name=item.get("name", ""),
            canonical_url=item.get("html_url", ""),
            description=item.get("description") or "",
            default_branch=item.get("default_branch") or "main",
            visibility=item.get("visibility") or "public",
            license_spdx=license_info.get("spdx_id") if license_info else None,
            stars=int(item.get("stargazers_count") or 0),
            size_kb=int(item.get("size") or 0),
            archived=bool(item.get("archived")),
            fork=bool(item.get("fork")),
            parent_url=(item.get("parent") or {}).get("html_url"),
            pushed_at=item.get("pushed_at"),
            topics=list(item.get("topics") or []),
            language=item.get("language"),
            raw={key: item.get(key) for key in ("id", "name", "full_name", "html_url", "language")},
        )

    async def aclose(self) -> None:
        await self._client.aclose()


class FixtureRepositoryProvider:
    """Repository provider backed by `tests/fixtures/repos` for offline gates.

    Every fixture directory contains `.reforge.json` with repository metadata;
    files on disk are the pinned source. Commit SHAs are content derived, so the
    same fixture always resolves to the same immutable commit.
    """

    name = "fixture"

    def __init__(self, root: Path | str) -> None:
        self.root = Path(root)
        self._index: dict[str, RepositoryMetadata] = {}
        self._load()

    def _load(self) -> None:
        if not self.root.exists():
            return
        for directory in sorted(self.root.iterdir()):
            if not directory.is_dir():
                continue
            meta_path = directory / ".reforge.json"
            if not meta_path.exists():
                continue
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            repository = RepositoryMetadata(
                provider=self.name,
                provider_repository_id=meta.get("id", directory.name),
                owner=meta.get("owner", "fixtures"),
                name=meta.get("name", directory.name),
                canonical_url=meta.get("url", f"https://example.invalid/{directory.name}"),
                description=meta.get("description", ""),
                default_branch=meta.get("branch", "main"),
                license_spdx=meta.get("license"),
                stars=int(meta.get("stars", 0)),
                size_kb=int(sum(p.stat().st_size for p in directory.rglob("*") if p.is_file()) / 1024),
                archived=bool(meta.get("archived", False)),
                fork=bool(meta.get("fork", False)),
                topics=list(meta.get("topics", [])),
                language=meta.get("language"),
                raw={"directory": directory.name, "hidden": bool(meta.get("hidden", False))},
            )
            self._index[repository.provider_repository_id] = repository
            self._index[repository.full_name] = repository

    def _directory(self, repository_id: str) -> Path:
        meta = self._index.get(repository_id)
        if meta is None:
            raise ProviderError(f"unknown fixture repository: {repository_id}")
        return self.root / str(meta.raw["directory"])

    def directory_for(self, repository_id: str) -> Path:
        """Public accessor used by snapshot acquisition for offline fixtures."""
        return self._directory(repository_id)

    def _commit_sha(self, repository_id: str) -> str:
        directory = self._directory(repository_id)
        digest = hashlib.sha256()
        for path in sorted(directory.rglob("*")):
            if path.is_file() and path.name != ".reforge.json":
                digest.update(path.relative_to(directory).as_posix().encode())
                digest.update(path.read_bytes())
        return digest.hexdigest()

    async def search_repositories(
        self, query: RepositorySearchQuery, *, db: AsyncSession | None = None, project_id: str | None = None
    ) -> list[RepositoryMetadata]:
        terms = [term for term in query.query.lower().split() if len(term) > 2]
        results: list[RepositoryMetadata] = []
        seen: set[str] = set()
        for meta in self._index.values():
            if meta.provider_repository_id in seen:
                continue
            if meta.raw.get("hidden"):
                # Spike-only fixtures stay available by id but never enter
                # normal discovery, so ranking gates remain stable.
                continue
            haystack = " ".join([meta.name, meta.owner, meta.description, *meta.topics]).lower()
            if not terms or any(term in haystack for term in terms):
                results.append(meta)
                seen.add(meta.provider_repository_id)
        results.sort(key=lambda item: item.stars, reverse=True)
        return results[: query.per_page]

    async def get_repository(
        self, repository_id: str, *, db: AsyncSession | None = None, project_id: str | None = None
    ) -> RepositoryMetadata:
        meta = self._index.get(repository_id)
        if meta is None:
            raise ProviderError(f"unknown fixture repository: {repository_id}")
        return meta

    async def get_repository_by_url(
        self, url: str, *, db: AsyncSession | None = None, project_id: str | None = None
    ) -> RepositoryMetadata:
        cleaned = (url or "").strip().rstrip("/").lower()
        parsed = parse_repository_url(url)
        seen: set[str] = set()
        for meta in self._index.values():
            if meta.provider_repository_id in seen:
                continue
            seen.add(meta.provider_repository_id)
            if meta.canonical_url.rstrip("/").lower() == cleaned:
                return meta
            if parsed is not None:
                owner, name = parsed
                if (
                    meta.name.lower() == name.lower()
                    and (meta.owner.lower() == owner.lower() or owner.lower() in {"fixtures", "github.com"})
                ):
                    return meta
                if meta.name.lower() == name.lower() or str(meta.raw.get("directory", "")).lower() == name.lower():
                    return meta
        raise ProviderError(f"repository not found: {url}")

    async def get_commit(
        self, repository_id: str, ref: str, *, db: AsyncSession | None = None
    ) -> CommitMetadata:
        return CommitMetadata(
            sha=self._commit_sha(repository_id),
            tree_sha=self._commit_sha(repository_id)[:40],
            committed_at="2026-01-01T00:00:00+00:00",
            message=f"fixture {ref}",
        )

    async def get_tree(
        self, repository_id: str, commit_sha: str, *, db: AsyncSession | None = None
    ) -> list[RepositoryTreeEntry]:
        directory = self._directory(repository_id)
        entries: list[RepositoryTreeEntry] = []
        for path in sorted(directory.rglob("*")):
            if path.is_file() and path.name != ".reforge.json":
                entries.append(
                    RepositoryTreeEntry(
                        path=path.relative_to(directory).as_posix(),
                        type="blob",
                        size=path.stat().st_size,
                    )
                )
        return entries

    async def get_file(
        self, repository_id: str, commit_sha: str, path: str, *, db: AsyncSession | None = None
    ) -> str:
        directory = self._directory(repository_id)
        target = (directory / path).resolve()
        if not str(target).startswith(str(directory.resolve())):
            raise ProviderError("path traversal is not allowed", details={"path": path})
        if not target.exists():
            return ""
        return target.read_text(encoding="utf-8", errors="replace")

    async def aclose(self) -> None:
        return None


def _int_or_none(value: str | None) -> int | None:
    try:
        return int(value) if value is not None else None
    except ValueError:
        return None


_provider: RepositoryProvider | None = None


def get_repository_provider() -> RepositoryProvider:
    global _provider
    if _provider is not None:
        return _provider
    settings = get_settings()
    if settings.repository_provider == "fixture":
        _provider = FixtureRepositoryProvider(settings.fixture_repos_dir)
    elif settings.repository_provider == "github":
        _provider = GitHubProvider(settings)
    else:
        raise ValueError(f"unsupported REPOSITORY_PROVIDER: {settings.repository_provider}")
    return _provider


def reset_repository_provider() -> None:
    global _provider
    _provider = None
