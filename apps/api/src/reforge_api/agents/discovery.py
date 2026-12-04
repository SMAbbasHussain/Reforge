"""Discovery Agent: queries, budgets, dedupe and weighted ranking (docs 7.2-7.5, 10)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from reforge_observability import get_logger
from reforge_provenance import LicenseStatus, license_status, normalize_spdx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from reforge_api.compatibility.chassis import chassis_alignment_score
from reforge_api.discovery.funnel import FunnelBudget, FunnelCandidate, run_funnel
from reforge_api.discovery.strategies import generate_search_strategies
from reforge_api.discovery.surfaces import (
    PRIORITY_LABELS,
    IntegrationSurface,
    choose_integration,
    composition_fit,
    surface_score,
)
from reforge_api.domain.enums import CandidateDecision
from reforge_api.domain.models import CandidateEvaluation, Project, Repository
from reforge_api.providers.github import RepositoryMetadata, RepositoryProvider
from reforge_api.settings import Settings, get_settings
from reforge_api.shared.ids import new_id
from reforge_api.shared.time import utcnow

log = get_logger(__name__)

WEIGHTS: dict[str, float] = {
    "functional_fit": 0.22,
    "technical_fit": 0.12,
    "chassis_alignment": 0.11,
    "maintenance_score": 0.12,
    "security_score": 0.09,
    "license_status": 0.11,
    "integration_effort": 0.08,
    "reuse_surface": 0.09,
    "composition_fit": 0.06,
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


def build_queries(
    module: dict[str, Any],
    max_queries: int,
    *,
    language: str | None = "typescript",
    framework: str | None = None,
) -> list[str]:
    """Backwards-compatible query list backed by the multi-intent strategies."""
    return [
        strategy.query
        for strategy in generate_search_strategies(
            module,
            language=language,
            framework=framework,
            max_strategies=max_queries,
        )
    ]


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


_SCORE_STOP_WORDS = frozenset(
    {
        "with",
        "from",
        "that",
        "this",
        "into",
        "over",
        "only",
        "have",
        "will",
        "your",
        "their",
        "using",
        "based",
    }
)


def score_candidate(
    candidate: RepositoryMetadata,
    module: dict[str, Any],
    *,
    language: str | None = None,
    packages: list[str] | None = None,
    chassis: Any = None,
    surfaces: list[IntegrationSurface] | None = None,
) -> dict[str, Any]:
    """Stage B relevance ranking with inspectable evidence.

    ``surfaces`` carries the reuse surfaces classified during manifest
    inspection. Without it (metadata-only scoring) the two composition
    components stay neutral so relative ranking is unchanged.
    """
    module_terms = {
        token
        for token in (
            f"{module.get('name', '')} {module.get('purpose', '')} "
            + " ".join(map(str, module.get("responsibilities") or []))
        )
        .lower()
        .replace("-", " ")
        .split()
        if len(token) > 3 and token not in _SCORE_STOP_WORDS
    }
    haystack = f"{candidate.name} {candidate.description} {' '.join(candidate.topics)}".lower()
    matched = sorted(term for term in module_terms if term in haystack)
    functional_fit = min(1.0, len(matched) / max(len(module_terms), 1) * 1.8)
    # Keyword evidence from an unknown 3-star personal repo is weak evidence.
    # Scale it by maturity so established libraries win ties against repos that
    # merely mention the module's words in their README.
    maturity = min(1.0, (candidate.stars or 0) / 100)
    functional_fit *= 0.55 + 0.45 * maturity

    technical_fit = 0.0
    if language and candidate.language:
        technical_fit = 1.0 if candidate.language.lower() == language.lower() else 0.35
    elif candidate.language:
        technical_fit = 0.7
    else:
        technical_fit = 0.4

    popularity = min(1.0, (candidate.stars or 0) ** 0.5 / 60)
    maintenance = round(0.45 * _recency_score(candidate.pushed_at) + 0.55 * popularity, 4)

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

    declared_strategy = str(
        module.get("composition_strategy") or module.get("compositionStrategy") or "extract"
    )
    if surfaces is None:
        reuse_component = 0.5
        composition_component = 0.5
        integration = None
    else:
        reuse_component = surface_score(surfaces)
        integration = choose_integration(surfaces, declared_strategy)
        composition_component = composition_fit(declared_strategy, integration)

    components = {
        "functional_fit": round(functional_fit, 4),
        "technical_fit": round(technical_fit, 4),
        "chassis_alignment": round(chassis_alignment_score(packages or [], chassis), 4),
        "maintenance_score": round(maintenance, 4),
        "security_score": round(min(security, security_component), 4),
        "license_status": round(license_component, 4),
        "integration_effort": round(integration_effort, 4),
        "reuse_surface": round(reuse_component, 4),
        "composition_fit": round(composition_component, 4),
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
            "declared_strategy": declared_strategy,
            "integration_surfaces": [surface.as_dict() for surface in (surfaces or [])],
            "recommended_integration": integration.as_dict() if integration else None,
        },
    }


def _format_why_selected(candidate: Any, module: dict[str, Any], strategy: str) -> str:
    module_name = str(module.get("name") or module.get("id") or "this module")
    scored = candidate.score or {}
    evidence = scored.get("evidence") or {}
    matched = [str(term) for term in (evidence.get("matched_terms") or [])][:4]
    parts: list[str] = []
    if candidate.user_supplied:
        parts.append(f"User-provided repository matched {module_name}")
    elif matched:
        parts.append(f"Matched {module_name} capabilities ({', '.join(matched)})")
    else:
        parts.append(f"Best available {strategy.replace('_', ' ')} candidate for {module_name}")
    integration = getattr(candidate, "integration", None)
    if integration is not None and integration.uses_reuse:
        parts.append(
            f"reuse via {PRIORITY_LABELS[integration.kind]} (priority {integration.priority})"
        )
    license_spdx = normalize_spdx(candidate.metadata.license_spdx)
    if license_spdx:
        parts.append(f"{license_spdx} license")
    if candidate.metadata.stars:
        parts.append(f"{candidate.metadata.stars:,} stars")
    total = scored.get("total")
    if isinstance(total, (int, float)):
        parts.append(f"fit score {total:.2f}")
    return "; ".join(parts) + "."


def _format_planned_usage(candidate: Any, module: dict[str, Any], strategy: str) -> str:
    integration = getattr(candidate, "integration", None)
    if integration is not None and integration.uses_reuse:
        return integration.rationale
    entry_files = [
        path
        for path in (candidate.files_inspected or [])
        if path not in {"package.json", "README.md"}
    ]
    if strategy == "package":
        pkgs = [str(p) for p in (module.get("package_dependencies") or []) if str(p).strip()]
        if pkgs:
            return f"Install package dependency ({', '.join(pkgs)}) and wire a canonical adapter."
        return "Install as a managed dependency with a thin adapter wrapper."
    if strategy == "adapt_pattern":
        if entry_files:
            return f"Adapt patterns from {', '.join(entry_files[:3])} into native module code."
        return "Use repository structure as an architectural reference for native code."
    if strategy == "generate":
        return "Reference only; module is configured for native code generation."
    if entry_files:
        return f"Extract TypeScript closure starting at {', '.join(entry_files[:3])}."
    return "Extract matching TypeScript source files with full provenance."


def _format_rejection_reason(candidate: Any, module: dict[str, Any]) -> str:
    module_name = str(module.get("name") or module.get("id") or "this module")
    prefix = "User-provided repo rejected" if candidate.user_supplied else "Rejected"
    reasons = [str(r).strip() for r in (candidate.reasons or []) if str(r).strip()]
    if reasons:
        # Deduplicate while preserving order
        unique = list(dict.fromkeys(reasons))
        return f"{prefix}: {'; '.join(unique[:3])}."
    return f"{prefix}: did not meet eligibility or fit criteria for {module_name}."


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
        user_repositories: list[str] | None = None,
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
        def _score_with_surfaces(
            candidate: RepositoryMetadata,
            module_doc: dict[str, Any],
            packages: list[str],
            funnel_candidate: FunnelCandidate,
        ) -> dict[str, Any]:
            return score_candidate(
                candidate,
                module_doc,
                language=budget.language,
                packages=packages,
                chassis=chassis,
                surfaces=funnel_candidate.surfaces,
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
            user_repositories=user_repositories,
            surface_scorer=_score_with_surfaces,
        )
        budget.used_queries = funnel_budget.used_queries
        budget.used_api_inspections = funnel_budget.used_api_inspections
        budget.used_clones = funnel_budget.used_clones
        budget.notes.extend(funnel_budget.notes)

        eligible = sorted(
            [candidate for candidate in outcome.shortlisted if candidate.tier_reached >= 2],
            key=lambda candidate: (
                float(candidate.score.get("total", 0.0)) + (0.08 if candidate.user_supplied else 0.0),
                1 if candidate.user_supplied else 0,
            ),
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
            why_selected = _format_why_selected(candidate, module, strategy)
            planned_usage = _format_planned_usage(candidate, module, strategy)
            entry_files = [
                path
                for path in (candidate.files_inspected or [])
                if path not in {"package.json", "README.md"}
            ]
            evidence = {
                **(scored.get("evidence") or {}),
                "url": candidate.metadata.canonical_url,
                "funnel_tier": candidate.tier_reached,
                "cache_hit": candidate.cache_hit,
                "user_supplied": candidate.user_supplied,
                "clone_approved": candidate.clone_approved,
                "chassis_alignment": candidate.chassis_alignment,
                "chassis_conflicts": candidate.chassis_conflicts,
                "injection_findings": candidate.injection_findings,
                "inspection_reasons": candidate.reasons,
                "files_inspected": candidate.files_inspected,
                "entry_files": entry_files,
                "composition_strategy": strategy,
                "declared_strategy": strategy,
                "recommended_strategy": (
                    candidate.integration.strategy if candidate.integration else None
                ),
                "integration_surfaces": [
                    surface.as_dict() for surface in candidate.surfaces
                ],
                "recommended_integration": (
                    candidate.integration.as_dict() if candidate.integration else None
                ),
                "why_selected": why_selected,
                "planned_usage": planned_usage,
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
                decision_reason=why_selected,
                rank=rank,
            )
            db.add(evaluation)
            evaluations.append(evaluation)

        # Persist rejected candidates with clear reasons (always keep all user-supplied
        # rejections plus up to 6 other rejected funnel candidates per module).
        rejected_all = [candidate for candidate in outcome.candidates if not candidate.passed]
        rejected_user = [candidate for candidate in rejected_all if candidate.user_supplied]
        rejected_other = [candidate for candidate in rejected_all if not candidate.user_supplied][:6]
        rejected_to_store = [*rejected_user, *rejected_other]
        next_rank = len(retained) + 1
        for candidate in rejected_to_store:
            repository = await self._upsert_repository(db, candidate.metadata)
            scored = candidate.score or {
                "total": 0.0,
                "chassis_alignment": float(candidate.chassis_alignment),
            }
            rejection_reason = _format_rejection_reason(candidate, module)
            evidence = {
                **(scored.get("evidence") or {}),
                "url": candidate.metadata.canonical_url,
                "funnel_tier": candidate.tier_reached,
                "cache_hit": candidate.cache_hit,
                "user_supplied": candidate.user_supplied,
                "clone_approved": False,
                "chassis_alignment": candidate.chassis_alignment,
                "chassis_conflicts": candidate.chassis_conflicts,
                "injection_findings": candidate.injection_findings,
                "inspection_reasons": candidate.reasons,
                "files_inspected": candidate.files_inspected,
                "composition_strategy": strategy,
                "declared_strategy": strategy,
                "recommended_strategy": (
                    candidate.integration.strategy if candidate.integration else None
                ),
                "integration_surfaces": [
                    surface.as_dict() for surface in candidate.surfaces
                ],
                "recommended_integration": (
                    candidate.integration.as_dict() if candidate.integration else None
                ),
                "rejection_reason": rejection_reason,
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
                    "total": float(scored.get("total", 0.0)),
                    "chassis_alignment": float(
                        scored.get("chassis_alignment", candidate.chassis_alignment)
                    ),
                    **{
                        key: value
                        for key, value in scored.items()
                        if key not in {"evidence", "total", "chassis_alignment"}
                    },
                },
                evidence=evidence,
                decision=CandidateDecision.REJECTED.value,
                decision_reason=rejection_reason,
                rank=next_rank,
            )
            next_rank += 1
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
    usable = [item for item in evaluations if item.decision != CandidateDecision.REJECTED.value]
    if not usable:
        return {
            "recommended": None,
            "alternatives": [],
            "confidence": 0.0,
            "requires_approval": True,
            "reason": "no eligible candidate found",
        }
    ordered = sorted(usable, key=lambda item: item.rank)
    best = ordered[0]
    evidence = best.evidence or {}
    integration = evidence.get("recommended_integration") or {}
    return {
        "recommended": best.repository_id,
        "alternatives": [item.repository_id for item in ordered[1:]],
        "confidence": float(best.scores.get("total", 0.0)),
        "requires_approval": best.scores.get("license_status", 0) < 1.0,
        "reason": best.decision_reason,
        "declared_strategy": evidence.get("declared_strategy"),
        "recommended_strategy": evidence.get("recommended_strategy"),
        "composition_priority": integration.get("priority"),
        "integration": integration or None,
    }
