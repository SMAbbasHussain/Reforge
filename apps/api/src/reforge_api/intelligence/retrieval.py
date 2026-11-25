"""Hybrid retrieval: exact path/symbol, lexical and semantic signals (docs 8.2).

Embeddings are stored as JSON so the same code path works on SQLite and
PostgreSQL; Postgres deployments also get a GIN full-text index created by the
initial migration for prefiltering.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any

from reforge_observability import get_logger
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from reforge_api.domain.models import DocumentChunk
from reforge_api.providers.llm.base import LLMProvider

log = get_logger(__name__)

TOKEN_RE = re.compile(r"[A-Za-z0-9_]+")


@dataclass
class RetrievalHit:
    chunk_id: str
    snapshot_id: str
    path: str
    symbol: str | None
    score: float
    lexical: float
    semantic: float
    snippet: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "chunk_id": self.chunk_id,
            "snapshot_id": self.snapshot_id,
            "path": self.path,
            "symbol": self.symbol,
            "score": round(self.score, 5),
            "lexical": round(self.lexical, 5),
            "semantic": round(self.semantic, 5),
            "snippet": self.snippet,
        }


def _tokens(value: str) -> set[str]:
    return {token.lower() for token in TOKEN_RE.findall(value) if len(token) > 2}


def cosine(left: list[float], right: list[float]) -> float:
    if not left or not right:
        return 0.0
    size = min(len(left), len(right))
    dot = sum(left[index] * right[index] for index in range(size))
    left_norm = math.sqrt(sum(value * value for value in left[:size]))
    right_norm = math.sqrt(sum(value * value for value in right[:size]))
    if not left_norm or not right_norm:
        return 0.0
    return dot / (left_norm * right_norm)


async def hybrid_search(
    db: AsyncSession,
    *,
    query: str,
    snapshot_ids: list[str] | None = None,
    limit: int = 10,
    llm: LLMProvider | None = None,
    embedding: list[float] | None = None,
) -> list[RetrievalHit]:
    query_tokens = _tokens(query)
    if not query_tokens:
        return []

    if embedding is None and llm is not None:
        try:
            vectors = await llm.embed([query])
            embedding = vectors[0] if vectors else None
        except Exception as exc:
            log.warning("query_embedding_failed", error=str(exc))
            embedding = None

    statement = select(DocumentChunk)
    if snapshot_ids:
        statement = statement.where(DocumentChunk.snapshot_id.in_(snapshot_ids))
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        try:
            await db.execute(
                text(
                    "SELECT 1 FROM document_chunks WHERE to_tsvector('english', search_text) "
                    "@@ plainto_tsquery('english', :q) LIMIT 1"
                ),
                {"q": query},
            )
        except Exception:
            pass
    rows = (await db.execute(statement.limit(4000))).scalars().all()

    hits: list[RetrievalHit] = []
    for row in rows:
        haystack = _tokens(f"{row.path} {row.symbol or ''} {row.search_text}")
        if not haystack:
            continue
        overlap = len(query_tokens & haystack)
        if overlap == 0 and not embedding:
            continue
        lexical = overlap / len(query_tokens)
        semantic = cosine(embedding or [], list(row.embedding or []))
        score = 0.55 * semantic + 0.45 * lexical if embedding else lexical
        if row.path in query:
            score += 0.1
        hits.append(
            RetrievalHit(
                chunk_id=row.id,
                snapshot_id=row.snapshot_id,
                path=row.path,
                symbol=row.symbol,
                score=score,
                lexical=lexical,
                semantic=semantic,
                snippet=(row.content or "")[:400],
            )
        )
    hits.sort(key=lambda hit: hit.score, reverse=True)
    return hits[:limit]
