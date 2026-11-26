"""Discovery Agent: queries, budgets, dedupe and weighted ranking (docs 7.2-7.5, 10)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from reforge_observability import get_logger
from reforge_provenance import LicenseStatus, license_status, normalize_spdx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from reforge_api.compatibility.chassis import chassis_alignment_score
from reforge_api.discovery.funnel import FunnelBudget, run_funnel
from reforge_api.domain.enums import CandidateDecision
from reforge_api.domain.models import CandidateEvaluation, Project, Repository
from reforge_api.providers.github import RepositoryMetadata, RepositoryProvider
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
    "functional_fit": 0.25,
    "technical_fit": 0.15,
    "chassis_alignment": 0.13,
    "maintenance_score": 0.14,
    "security_score": 0.11,
    "license_status": 0.12,
    "integration_effort": 0.10,
}


@dataclass
class DiscoveryBudget:
    max_queries_per_module: int = 6
    max_candidates_per_module: int = 12
    max_candidates_retained: int = 60
    language: str = "typescript"

    max_api_inspections_per_module: int = 24
    max_targeted_inspections_per_module: int = 6
    max_clones_per_module: int = 1

    used_queries: int = 0
    used_candidates: int = 0
    used_api_inspections: int = 0
    used_clones: int = 0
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
    candidate: RepositoryMetadata,
    module: dict[str, Any],
    *,
    language: str | None = None,
    packages: list[str] | None = None,
    chassis: Any = None,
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
        "chassis_alignment": round(chassis_alignment_score(packages or [], chassis), 4),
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
            "packages": sorted(packages or []),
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
        strategy = str(
            module.get("composition_strategy")
            or module.get("compositionStrategy")
            or "extract"
        )
        chassis = project.target_chassis or None
        funnel_budget = FunnelBudget(
            max_queries=budget.max_queries_per_module,
            max_api_inspections=budget.max_api_inspections_per_module,
            max_targeted_inspections=budget.max_targeted_inspections_per_module,
            max_clones_per_module=budget.max_clones_per_module,
            max_candidates=budget.max_candidates_per_module,
            language=budget.language or None,
        )
        outcome = await run_funnel(
            provider=self.provider,
            module=module,
            budget=funnel_budget,
            target_license=project.target_license or "PROPRIETARY",
            composition_strategy=strategy,
            chassis=chassis,
            db=db,
            project_id=project.id,
            scorer=lambda candidate, module_doc, packages: score_candidate(
                candidate,
                module_doc,
                language=budget.language,
                packages=packages,
                chassis=chassis,
            ),
        )
        budget.used_queries = funnel_budget.used_queries
        budget.used_api_inspections = funnel_budget.used_api_inspections
        budget.used_clones = funnel_budget.used_clones
        budget.notes.extend(funnel_budget.notes)

        eligible = sorted(
            [candidate for candidate in outcome.shortlisted if candidate.tier_reached >= 2],
            key=lambda candidate: float(candidate.score.get("total", 0.0)),
            reverse=True,
        )
        retained = eligible[: budget.max_candidates_per_module]

        evaluations: list[CandidateEvaluation] = []
        for rank, candidate in enumerate(retained, start=1):
            repository = await self._upsert_repository(db, candidate.metadata)
            scored = candidate.score or {}
            decision = (
                CandidateDecision.NEEDS_REVIEW.value
                if candidate.license_decision is not None
                and candidate.license_decision.requires_approval
                else CandidateDecision.SHORTLISTED.value
            )
            evidence = {
                **(scored.get("evidence") or {}),
                "funnel_tier": candidate.tier_reached,
                "cache_hit": candidate.cache_hit,
                "clone_approved": candidate.clone_approved,
                "chassis_alignment": candidate.chassis_alignment,
                "chassis_conflicts": candidate.chassis_conflicts,
                "injection_findings": candidate.injection_findings,
                "inspection_reasons": candidate.reasons,
                "license_decision": (
                    candidate.license_decision.as_dict() if candidate.license_decision else None
                ),
            }
            evaluation = CandidateEvaluation(
                id=new_id("cand"),
                project_id=project.id,
                blueprint_version_id=blueprint_version_id,
                module_id=str(module.get("id")),
                repository_id=repository.id,
                chassis_alignment=float(candidate.chassis_alignment),
                scores={
                    key: value
                    for key, value in scored.items()
                    if key != "evidence"
                },
                evidence=evidence,
                decision=decision,
                decision_reason=(
                    f"Ranked #{rank} by weighted fit for module {module.get('id')} "
                    f"after tier {candidate.tier_reached} funnel inspection"
                ),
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
