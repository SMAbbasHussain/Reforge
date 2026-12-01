"""Unit tests for GitHubProvider 304 Not Modified cache revalidation."""

from __future__ import annotations

from datetime import timedelta

import httpx
from fastapi import FastAPI
from reforge_api.db import get_session_factory
from reforge_api.domain.models import ProviderResponse
from reforge_api.providers.github import GitHubProvider
from reforge_api.settings import Settings
from reforge_api.shared.ids import new_id
from reforge_api.shared.time import utcnow


async def test_github_provider_handles_304_when_cache_ttl_expired(app: FastAPI) -> None:
    factory = app.dependency_overrides[get_session_factory]()
    settings = Settings(github_token="test-token")
    provider = GitHubProvider(settings)

    seen_headers: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_headers.append(dict(request.headers))
        if request.headers.get("if-none-match") == 'W/"abc"':
            return httpx.Response(304, content=b"")
        return httpx.Response(200, json={"sha": "deadbeef"})

    await provider._client.aclose()
    provider._client = httpx.AsyncClient(
        base_url="https://api.github.com",
        transport=httpx.MockTransport(handler),
    )

    try:
        async with factory() as db:
            # First seed an expired cache entry with an ETag
            import hashlib
            import json

            cache_key = hashlib.sha256(
                json.dumps({"path": "/repositories/613977151/commits/main", "params": {}}, sort_keys=True).encode()
            ).hexdigest()
            db.add(
                ProviderResponse(
                    id=new_id("pcr"),
                    provider="github",
                    cache_key=cache_key,
                    etag='W/"abc"',
                    body={"sha": "cached-sha-123"},
                    expires_at=utcnow() - timedelta(hours=1),
                )
            )
            await db.commit()

            payload = await provider._get(
                "/repositories/613977151/commits/main",
                db=db,
            )
            assert payload == {"sha": "cached-sha-123"}
            assert seen_headers[0].get("if-none-match") == 'W/"abc"'
    finally:
        await provider._client.aclose()
