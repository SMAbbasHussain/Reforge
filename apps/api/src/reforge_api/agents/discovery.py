"""Discovery Agent: queries, budgets, dedupe and weighted ranking (docs 7.2-7.5, 10)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from reforge_observability import get_logger
from reforge_provenance import LicenseStatus, license_status, normalize_spdx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from reforge_api.domain.enums import CandidateDecision
from reforge_api.domain.models import CandidateEvaluation, Project, Repository
from reforge_api.providers.github import RepositoryMetadata, RepositoryProvider, RepositorySearchQuery
from reforge_api.settings import Settings, get_settings
from reforge_api.shared.ids import new_id
from reforge_api.shared.time import utcnow

log = get_logger(__name__)

QUERY_TEMPLATES = (
    "{name}",
    "{name} library",
    "{name} module typescript",
    "{responsibility}",
    "open source {name} implementation",
    "{name} server",
)

WEIGHTS: dict[str, float] = {
    "functional_fit": 0.28,
    "technical_fit": 0.2,
    "maintenance_score": 0.16,
    "security_score": 0.12,
    "license_status": 0.12,
    "integration_effort": 0.12,
}


@dataclass
class DiscoveryBudget:
    max_queries_per_module: int = 6
    max_candidates_per_module: int = 12
    max_candidates_retained: int = 60
    language: str = "typescript"

    used_queries: int = 0
    used_candidates: int = 0
    exhausted: bool = False
    notes: list[str] = field(default_factory=list)

    def can_query(self) -> bool:
        return self.used_queries < self.max_queries_per_module and not self.exhausted

    def record_query(self) -> None:
        self.used_queries += 1
        if self.used_queries >= self.max_queries_per_module:
            self.notes.append("query budget reached")

    def record_candidates(self, count: int) -> None:
        self.used_candidates += count
        if self.used_candidates >= self.max_candidates_retained:
            self.exhausted = True
            self.notes.append("candidate budget reached")


def build_queries(module: dict[str, Any], max_queries: int) -> list[str]:
    responsibilities = module.get("responsibilities") or []
    responsibility = str(responsibilities[0]) if responsibilities else str(module.get("purpose") or "")
    queries: list[str] = []
    for template in QUERY_TEMPLATES:
        if len(queries) >= max_queries:
            break
        query = template.format(name=str(module.get("name", "")).strip(), responsibility=responsibility)
        query = " ".join(query.split())
        if query and query.lower() not in {existing.lower() for existing in queries}:
            queries.append(query)
    return queries[:max_queries]


def dedupe(candidates: list[RepositoryMetadata]) -> list[RepositoryMetadata]:
    """Dedupe by provider id and canonical URL; drop forks of a present upstream."""
    by_key: dict[str, RepositoryMetadata] = {}
    for candidate in candidates:
        key = candidate.provider_repository_id or candidate.canonical_url.lower()
        by_key.setdefault(key, candidate)
    upstream_urls = {
        candidate.canonical_url for candidate in by_key.values() if not candidate.fork
    }
    return [
        candidate
        for candidate in by_key.values()
        if not (candidate.fork and candidate.parent_url in upstream_urls)
    ]


def eligibility(
    candidate: RepositoryMetadata, *, language: str | None, max_size_kb: int = 200_000
) -> tuple[bool, list[str]]:
    """Stage A eligibility filters (docs 7.5)."""
    reasons: list[str] = []
    if candidate.archived:
        reasons.append("repository is archived")
    if candidate.size_kb > max_size_kb:
        reasons.append(f"repository exceeds size limit ({candidate.size_kb} KB)")
    status = license_status(candidate.license_spdx)
    if status is LicenseStatus.DENIED:
        reasons.append(f"license {candidate.license_spdx} is not reusable")
    if language and candidate.language and candidate.language.lower() != language.lower():
        reasons.append(f"language {candidate.language} does not match {language}")
    return (not reasons, reasons)


def _recency_score(pushed_at: str | None) -> float:
    if not pushed_at:
        return 0.3
    try:
        from datetime import datetime

        pushed = datetime.fromisoformat(pushed_at.replace("Z", "+00:00"))
        days = max((utcnow() - pushed).days, 0)
    except ValueError:
        return 0.3
    if days <= 90:
        return 1.0
    if days <= 365:
        return 0.75
    if days <= 730:
        return 0.5
    return 0.25


def score_candidate(
    candidate: RepositoryMetadata, module: dict[str, Any], *, language: str | None = None
) -> dict[str, Any]:
    """Stage B relevance ranking with inspectable evidence."""
    module_terms = {
        token
        for token in (
            f"{module.get('name', '')} {module.get('purpose', '')} "
            + " ".join(map(str, module.get("responsibilities") or []))
        )
        .lower()
        .replace("-", " ")
        .split()
        if len(token) > 3
    }
    haystack = f"{candidate.name} {candidate.description} {' '.join(candidate.topics)}".lower()
    matched = sorted(term for term in module_terms if term in haystack)
    functional_fit = min(1.0, len(matched) / max(len(module_terms), 1) * 1.8)

    technical_fit = 0.0
    if language and candidate.language:
        technical_fit = 1.0 if candidate.language.lower() == language.lower() else 0.35
    elif candidate.language:
        technical_fit = 0.7
    else:
        technical_fit = 0.4

    popularity = min(1.0, (candidate.stars or 0) ** 0.5 / 60)
    maintenance = round(0.65 * _recency_score(candidate.pushed_at) + 0.35 * popularity, 4)

    spdx = normalize_spdx(candidate.license_spdx)
    status = license_status(spdx)
    license_component = {
        LicenseStatus.ALLOWED: 1.0,
        LicenseStatus.NEEDS_REVIEW: 0.4,
        LicenseStatus.UNKNOWN: 0.15,
        LicenseStatus.DENIED: 0.0,
    }[status]

    size_kb = candidate.size_kb or 0
    integration_effort = 1.0 if size_kb < 5_000 else 0.6 if size_kb < 40_000 else 0.3
    security = 0.7 if candidate.archived else 0.9
    security_component = 0.85

    components = {
        "functional_fit": round(functional_fit, 4),
        "technical_fit": round(technical_fit, 4),
        "maintenance_score": round(maintenance, 4),
        "security_score": round(min(security, security_component), 4),
        "license_status": round(license_component, 4),
        "integration_effort": round(integration_effort, 4),
    }
    total = round(sum(components[key] * weight for key, weight in WEIGHTS.items()), 4)
    return {
        **components,
        "total": total,
        "evidence": {
            "matched_terms": matched,
            "stars": candidate.stars,
            "size_kb": size_kb,
            "pushed_at": candidate.pushed_at,
            "license_spdx": spdx,
            "license_status": status.value,
            "archived": candidate.archived,
            "fork": candidate.fork,
            "language": candidate.language,
            "url": candidate.canonical_url,
        },
    }


class DiscoveryAgent:
    """Searches providers, dedupes, filters and ranks candidates."""

    def __init__(
        self, provider: RepositoryProvider, settings: Settings | None = None
    ) -> None:
        self.provider = provider
        self.settings = settings or get_settings()

    async def discover_module(
        self,
        db: AsyncSession,
        *,
        project: Project,
        blueprint_version_id: str,
        module: dict[str, Any],
        budget: DiscoveryBudget,
    ) -> list[CandidateEvaluation]:
        candidates: list[RepositoryMetadata] = []
        for query_text in build_queries(module, budget.max_queries_per_module):
            if not budget.can_query():
                break
            budget.record_query()
            try:
                results = await self.provider.search_repositories(
                    RepositorySearchQuery(
                        query=query_text,
                        language=budget.language or None,
                        per_page=min(budget.max_candidates_per_module, 20),
                    ),
                    db=db,
                    project_id=project.id,
                )
            except Exception as exc:
                log.warning("discovery_query_failed", query=query_text, error=str(exc))
                budget.notes.append(f"query failed: {query_text}")
                continue
            candidates.extend(results)
            budget.record_candidates(len(results))
            if budget.exhausted:
                break

        unique = dedupe(candidates)
        eligible: list[tuple[RepositoryMetadata, dict[str, Any]]] = []
        rejected: list[tuple[RepositoryMetadata, list[str]]] = []
        for candidate in unique:
            ok, reasons = eligibility(candidate, language=budget.language)
            if not ok:
                rejected.append((candidate, reasons))
                continue
            scored = score_candidate(candidate, module, language=budget.language)
            eligible.append((candidate, scored))

        eligible.sort(key=lambda item: item[1]["total"], reverse=True)
        retained = eligible[: budget.max_candidates_per_module]

        evaluations: list[CandidateEvaluation] = []
        for rank, (candidate, scored) in enumerate(retained, start=1):
            repository = await self._upsert_repository(db, candidate)
            evaluation = CandidateEvaluation(
                id=new_id("cand"),
                project_id=project.id,
                blueprint_version_id=blueprint_version_id,
                module_id=str(module.get("id")),
                repository_id=repository.id,
                scores={key: value for key, value in scored.items() if key != "evidence"},
                evidence=scored["evidence"],
                decision=CandidateDecision.SHORTLISTED.value,
                decision_reason=f"Ranked #{rank} by weighted fit for module {module.get('id')}",
                rank=rank,
            )
            db.add(evaluation)
            evaluations.append(evaluation)
        await db.flush()
        return evaluations

    async def _upsert_repository(self, db: AsyncSession, candidate: RepositoryMetadata) -> Repository:
        existing = (
            await db.execute(
                select(Repository).where(Repository.canonical_url == candidate.canonical_url)
            )
        ).scalar_one_or_none()
        if existing is None:
            existing = Repository(
                id=new_id("repo"),
                provider=candidate.provider,
                provider_repository_id=candidate.provider_repository_id,
                owner=candidate.owner,
                name=candidate.name,
                canonical_url=candidate.canonical_url,
            )
            db.add(existing)
        existing.description = candidate.description
        existing.default_branch = candidate.default_branch
        existing.visibility = candidate.visibility
        existing.license_spdx = normalize_spdx(candidate.license_spdx)
        existing.stars = candidate.stars
        existing.size_kb = candidate.size_kb
        existing.archived = candidate.archived
        existing.metadata_json = {
            "topics": candidate.topics,
            "language": candidate.language,
            "fork": candidate.fork,
            "parent_url": candidate.parent_url,
        }
        existing.last_metadata_sync_at = utcnow()
        await db.flush()
        return existing


def selection_output(evaluations: list[CandidateEvaluation]) -> dict[str, Any]:
    """Stage D selection summary (docs 10.2)."""
    if not evaluations:
        return {
            "recommended": None,
            "alternatives": [],
            "confidence": 0.0,
            "requires_approval": True,
            "reason": "no eligible candidate found",
        }
    ordered = sorted(evaluations, key=lambda item: item.rank)
    best = ordered[0]
    return {
        "recommended": best.repository_id,
        "alternatives": [item.repository_id for item in ordered[1:]],
        "confidence": float(best.scores.get("total", 0.0)),
        "requires_approval": best.scores.get("license_status", 0) < 1.0,
        "reason": best.decision_reason,
    }
