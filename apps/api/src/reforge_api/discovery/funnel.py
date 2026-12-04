"""Progressive discovery funnel (ADR 0009, docs 7).

Cloning and indexing every candidate per module is slow and expensive. The
funnel spends the cheapest checks first and only marks the top finalists for a
full clone:

Tier 0  Persistent repository intelligence cache.
Tier 1  Provider search metadata (language, license, recency, archived).
Tier 2  Batched manifest/README/tree inspection; chassis and size rejection
        happens before any clone.
Tier 3  Targeted entry-point file inspection for a small shortlist.
Tier 4  Clone approval for the top 1-2 finalists per module.

The funnel never clones. It emits ``clone_approved`` evidence consumed by the
repository-acquisition stage, which is the only stage allowed to create a
snapshot.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any

from reforge_blueprint_schema import TargetChassis
from reforge_observability import get_logger
from reforge_provenance import LicenseDecision, evaluate_license_policy
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from reforge_api.compatibility.chassis import (
    chassis_alignment_score,
    detect_chassis_conflicts,
    manifest_packages,
)
from reforge_api.discovery.strategies import (
    framework_hint,
    generate_search_strategies,
    search_fields_for,
    search_topics_for,
    strategy_intents,
)
from reforge_api.discovery.surfaces import (
    IntegrationChoice,
    IntegrationSurface,
    choose_integration,
    declared_strategy_satisfied,
    detect_surfaces,
)
from reforge_api.domain.models import Repository
from reforge_api.providers.github import (
    RepositoryMetadata,
    RepositoryProvider,
    RepositorySearchQuery,
    parse_repository_url,
)
from reforge_api.security.injection import scan_untrusted_text

log = get_logger(__name__)

TIER_NAMES = {
    0: "cache",
    1: "metadata_search",
    2: "manifest_inspection",
    3: "entrypoint_inspection",
    4: "clone_finalist",
}

ENTRY_CANDIDATES = (
    "src/index.ts",
    "src/index.tsx",
    "index.ts",
    "src/main.ts",
    "src/server.ts",
    "src/app.ts",
    "index.js",
    "src/index.js",
)

SUSPICIOUS_SCRIPTS = {"preinstall", "install", "postinstall", "prepare"}


@dataclass
class FunnelBudget:
    max_queries: int = 6
    max_api_inspections: int = 24
    max_targeted_inspections: int = 6
    max_clones_per_module: int = 1
    max_candidates: int = 12
    language: str | None = "typescript"

    used_queries: int = 0
    used_api_inspections: int = 0
    used_targeted_inspections: int = 0
    used_clones: int = 0
    exhausted: bool = False
    query_intents: dict[str, int] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    @property
    def remaining_api_inspections(self) -> int:
        return max(self.max_api_inspections - self.used_api_inspections, 0)


@dataclass
class FunnelCandidate:
    metadata: RepositoryMetadata
    tier_reached: int = 0
    passed: bool = True
    cache_hit: bool = False
    user_supplied: bool = False
    commit_sha: str | None = None
    inspection_failed: bool = False
    tree_paths: list[str] = field(default_factory=list)
    files_inspected: list[str] = field(default_factory=list)
    package_json: dict[str, Any] = field(default_factory=dict)
    packages: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)
    injection_findings: list[dict[str, str]] = field(default_factory=list)
    license_decision: LicenseDecision | None = None
    chassis_alignment: float = 1.0
    chassis_conflicts: list[dict[str, Any]] = field(default_factory=list)
    clone_approved: bool = False
    score: dict[str, Any] = field(default_factory=dict)
    readme_excerpt: str = ""
    surfaces: list[IntegrationSurface] = field(default_factory=list)
    integration: IntegrationChoice | None = None


SurfaceScorer = Callable[
    [RepositoryMetadata, dict[str, Any], list[str], FunnelCandidate], dict[str, Any]
]


@dataclass
class FunnelOutcome:
    module_id: str
    candidates: list[FunnelCandidate] = field(default_factory=list)
    tier_counts: dict[str, Any] = field(default_factory=dict)
    finalists: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    @property
    def shortlisted(self) -> list[FunnelCandidate]:
        return [candidate for candidate in self.candidates if candidate.passed]

    def as_dict(self) -> dict[str, Any]:
        return {
            "module_id": self.module_id,
            "tier_counts": self.tier_counts,
            "finalists": self.finalists,
            "notes": self.notes,
            "candidates": [
                {
                    "repository": candidate.metadata.canonical_url,
                    "tier_reached": candidate.tier_reached,
                    "passed": candidate.passed,
                    "cache_hit": candidate.cache_hit,
                    "clone_approved": candidate.clone_approved,
                    "chassis_alignment": candidate.chassis_alignment,
                    "reasons": candidate.reasons,
                    "files_inspected": candidate.files_inspected,
                    "surfaces": [surface.as_dict() for surface in candidate.surfaces],
                    "integration": (
                        candidate.integration.as_dict() if candidate.integration else None
                    ),
                }
                for candidate in self.candidates
            ],
        }


_STOP_TERMS = frozenset(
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
        "about",
        "using",
        "based",
        "module",
        "service",
        "application",
        "system",
    }
)


def _terms(module: dict[str, Any]) -> list[str]:
    values = [
        str(module.get("name") or ""),
        str(module.get("purpose") or ""),
        *[str(value) for value in module.get("responsibilities") or []],
    ]
    terms: list[str] = []
    for value in values:
        for token in value.lower().replace("-", " ").split():
            cleaned = token.strip(".,;:()[]")
            if len(cleaned) > 3 and cleaned not in _STOP_TERMS and cleaned not in terms:
                terms.append(cleaned)
    return terms[:8]


def _repository_to_metadata(repository: Repository) -> RepositoryMetadata:
    metadata = repository.metadata_json or {}
    return RepositoryMetadata(
        provider=repository.provider,
        provider_repository_id=repository.provider_repository_id,
        owner=repository.owner,
        name=repository.name,
        canonical_url=repository.canonical_url,
        description=repository.description,
        default_branch=repository.default_branch,
        visibility=repository.visibility,
        license_spdx=repository.license_spdx,
        stars=repository.stars,
        size_kb=repository.size_kb,
        archived=repository.archived,
        fork=bool(metadata.get("fork")),
        parent_url=metadata.get("parent_url"),
        topics=list(metadata.get("topics") or []),
        language=metadata.get("language"),
    )


async def cached_candidates(
    db: AsyncSession | None, module: dict[str, Any], *, limit: int = 8
) -> list[RepositoryMetadata]:
    """Tier 0: reuse repositories already present in persistent intelligence."""
    if db is None:
        return []
    terms = _terms(module)
    if not terms:
        return []
    filters = [
        or_(Repository.name.ilike(f"%{term}%"), Repository.description.ilike(f"%{term}%"))
        for term in terms[:5]
    ]
    rows = (
        await db.execute(
            select(Repository)
            .where(or_(*filters))
            .order_by(Repository.stars.desc())
            .limit(limit)
        )
    ).scalars().all()
    return [_repository_to_metadata(row) for row in rows]


def _dedupe(candidates: Iterable[RepositoryMetadata]) -> list[RepositoryMetadata]:
    by_key: dict[str, RepositoryMetadata] = {}
    for candidate in candidates:
        key = candidate.provider_repository_id or candidate.canonical_url.lower()
        by_key.setdefault(key, candidate)
    upstream = {candidate.canonical_url for candidate in by_key.values() if not candidate.fork}
    return [
        candidate
        for candidate in by_key.values()
        if not (candidate.fork and candidate.parent_url in upstream)
    ]


def _metadata_eligible(
    candidate: RepositoryMetadata,
    language: str | None,
    *,
    min_stars: int | None = None,
    enforce_language: bool = True,
) -> tuple[bool, list[str]]:
    reasons: list[str] = []
    if candidate.archived:
        reasons.append("repository is archived")
    if candidate.size_kb and candidate.size_kb > 200_000:
        reasons.append(f"repository is too large ({candidate.size_kb} KB)")
    if (
        enforce_language
        and language
        and candidate.language
        and candidate.language.lower() != language.lower()
    ):
        reasons.append(f"language {candidate.language} does not match {language}")
    if min_stars is not None and (candidate.stars or 0) < min_stars:
        reasons.append(
            f"repository has too few stars ({candidate.stars or 0}) to be a reliable composition base"
        )
    return (not reasons, reasons)


async def _inspect_manifest(
    provider: RepositoryProvider,
    candidate: FunnelCandidate,
    *,
    target_license: str,
    composition_strategy: str,
    chassis: TargetChassis | dict[str, Any] | None,
) -> None:
    """Tier 2: inspect tree, package.json and README without cloning."""
    try:
        commit = await provider.get_commit(
            candidate.metadata.provider_repository_id, candidate.metadata.default_branch
        )
        candidate.commit_sha = commit.sha
        tree, package_text, readme_text = await asyncio.gather(
            provider.get_tree(candidate.metadata.provider_repository_id, commit.sha),
            provider.get_file(candidate.metadata.provider_repository_id, commit.sha, "package.json"),
            provider.get_file(candidate.metadata.provider_repository_id, commit.sha, "README.md"),
        )
        candidate.tree_paths = [entry.path for entry in tree if entry.type == "blob"]
        candidate.files_inspected.append("package.json")
        if readme_text:
            candidate.files_inspected.append("README.md")
            candidate.readme_excerpt = readme_text[:8000]
            candidate.injection_findings = [
                finding.as_dict() for finding in scan_untrusted_text(readme_text, path="README.md")
            ]
    except Exception as exc:  # provider failures must not abort the whole module
        # A failed inspection (404 on commit/tree, rate limit, ...) must not
        # reject the candidate outright — especially user-supplied repos, which
        # the user deliberately chose as a composition base. Keep it eligible
        # and let metadata-only scoring rank it.
        candidate.inspection_failed = True
        candidate.reasons.append(f"metadata inspection failed: {str(exc)[:200]}")
        return

    if package_text:
        try:
            candidate.package_json = json.loads(package_text)
        except json.JSONDecodeError:
            candidate.package_json = {}
            candidate.reasons.append("package.json is not valid JSON")
    candidate.packages = manifest_packages(candidate.package_json)
    candidate.chassis_alignment = chassis_alignment_score(candidate.packages, chassis)
    conflicts = detect_chassis_conflicts(candidate.packages, chassis)
    candidate.chassis_conflicts = [conflict.as_dict() for conflict in conflicts]
    if conflicts:
        candidate.passed = False
        candidate.reasons.extend(conflict.message for conflict in conflicts)
        return

    declared_license = candidate.metadata.license_spdx
    if not declared_license and candidate.package_json:
        declared_license = candidate.package_json.get("license")
    decision = evaluate_license_policy(
        target_license, [declared_license], composition_strategy
    )
    candidate.license_decision = decision
    if decision.requires_approval:
        candidate.reasons.append(decision.reason)

    scripts = candidate.package_json.get("scripts") or {}
    if isinstance(scripts, dict):
        risky = sorted(name for name in scripts if str(name).lower() in SUSPICIOUS_SCRIPTS)
        if risky:
            candidate.reasons.append(
                f"package lifecycle scripts disabled during fetch: {', '.join(risky)}"
            )

    # Classify how this repository can actually be reused (Part 1 priority).
    candidate.surfaces = detect_surfaces(
        package_json=candidate.package_json,
        tree_paths=candidate.tree_paths,
        readme_text=candidate.readme_excerpt,
        description=candidate.metadata.description,
        topics=candidate.metadata.topics,
    )
    candidate.integration = choose_integration(candidate.surfaces, composition_strategy)
    satisfied, requirement_reason = declared_strategy_satisfied(
        composition_strategy, candidate.surfaces
    )
    if not satisfied:
        candidate.passed = False
        candidate.reasons.append(requirement_reason)
        return


async def _inspect_entrypoints(
    provider: RepositoryProvider,
    candidate: FunnelCandidate,
) -> None:
    """Tier 3: inspect a handful of entry files for fit and injection."""
    if not candidate.commit_sha:
        return
    wanted = [path for path in ENTRY_CANDIDATES if path in set(candidate.tree_paths)]
    if not wanted:
        wanted = [
            path
            for path in candidate.tree_paths
            if path.endswith((".ts", ".tsx", ".js")) and "node_modules" not in path
        ][:3]
    if not wanted:
        candidate.passed = False
        candidate.reasons.append("no TypeScript entry points found")
        return
    for path in wanted[:3]:
        try:
            text = await provider.get_file(
                candidate.metadata.provider_repository_id, candidate.commit_sha, path
            )
        except Exception as exc:
            candidate.reasons.append(f"entry inspection failed for {path}: {str(exc)[:120]}")
            continue
        candidate.files_inspected.append(path)
        findings = scan_untrusted_text(text, path=path)
        if findings:
            candidate.injection_findings.extend(finding.as_dict() for finding in findings)


async def run_funnel(
    *,
    provider: RepositoryProvider,
    module: dict[str, Any],
    budget: FunnelBudget,
    target_license: str,
    composition_strategy: str,
    chassis: TargetChassis | dict[str, Any] | None = None,
    db: AsyncSession | None = None,
    project_id: str | None = None,
    scorer: Callable[[RepositoryMetadata, dict[str, Any], list[str]], dict[str, Any]] | None = None,
    surface_scorer: SurfaceScorer | None = None,
    cached: list[RepositoryMetadata] | None = None,
    user_repositories: list[str] | None = None,
) -> FunnelOutcome:
    module_id = str(module.get("id") or "")
    module_name = str(module.get("name") or module_id)
    outcome = FunnelOutcome(module_id=module_id)
    candidates: list[FunnelCandidate] = []

    # Tier 0: persistent repository intelligence.
    for metadata in cached if cached is not None else await cached_candidates(db, module):
        candidates.append(
            FunnelCandidate(metadata=metadata, tier_reached=0, cache_hit=True)
        )

    # User-supplied repository links (optional planning input): always inspect them!
    by_url: dict[str, FunnelCandidate] = {
        candidate.metadata.canonical_url.rstrip("/").lower(): candidate
        for candidate in candidates
    }
    for raw_url in user_repositories or []:
        url = str(raw_url or "").strip()
        if not url:
            continue
        key = url.rstrip("/").lower()
        if key in by_url:
            by_url[key].user_supplied = True
            continue
        resolver = getattr(provider, "get_repository_by_url", None)
        if callable(resolver):
            try:
                resolved = await resolver(url, db=db, project_id=project_id)
                resolved_key = resolved.canonical_url.rstrip("/").lower()
                if resolved_key in by_url:
                    by_url[resolved_key].user_supplied = True
                else:
                    cand = FunnelCandidate(metadata=resolved, tier_reached=0, user_supplied=True)
                    candidates.append(cand)
                    by_url[resolved_key] = cand
                    by_url[key] = cand
                continue
            except Exception as exc:
                parsed = parse_repository_url(url)
                owner, name = parsed if parsed else ("user-link", hashlib.sha256(url.encode()).hexdigest()[:10])
                placeholder = RepositoryMetadata(
                    provider=getattr(provider, "name", "github"),
                    provider_repository_id=f"user-unresolved-{hashlib.sha256(url.encode()).hexdigest()[:12]}",
                    owner=owner,
                    name=name,
                    canonical_url=url,
                    description="User-provided repository link (could not be fetched).",
                )
                failed_cand = FunnelCandidate(
                    metadata=placeholder,
                    tier_reached=1,
                    passed=False,
                    user_supplied=True,
                    reasons=[f"User-provided repository could not be accessed: {str(exc)[:180]}"],
                )
                candidates.append(failed_cand)
                by_url[key] = failed_cand

    # Tier 1: provider search metadata through multiple independent intents.
    seen_urls = {candidate.metadata.canonical_url.rstrip("/").lower() for candidate in candidates}
    search_results: list[RepositoryMetadata] = []
    strategies = generate_search_strategies(
        module,
        language=budget.language,
        framework=framework_hint(chassis),
        max_strategies=budget.max_queries,
    )
    outcome.tier_counts["search_intents"] = len(strategy_intents(strategies))
    topic_hints = search_topics_for(module)
    for strategy in strategies:
        if budget.used_queries >= budget.max_queries:
            budget.notes.append("query budget reached")
            break
        budget.used_queries += 1
        budget.query_intents[strategy.intent.value] = (
            budget.query_intents.get(strategy.intent.value, 0) + 1
        )
        try:
            results = await provider.search_repositories(
                RepositorySearchQuery(
                    query=strategy.query,
                    language=budget.language or None,
                    per_page=min(budget.max_candidates, 20),
                    in_fields=search_fields_for(strategy.intent),
                    topics=topic_hints,
                ),
                db=db,
                project_id=project_id,
            )
        except Exception as exc:
            budget.notes.append(f"{strategy.intent.value} query failed: {strategy.query}")
            log.warning(
                "discovery_query_failed",
                query=strategy.query,
                intent=strategy.intent.value,
                error=str(exc),
            )
            continue
        search_results.extend(results)
        if len(search_results) >= budget.max_candidates:
            break

    for metadata in _dedupe(search_results):
        norm_url = metadata.canonical_url.rstrip("/").lower()
        if norm_url in seen_urls:
            continue
        seen_urls.add(norm_url)
        candidates.append(FunnelCandidate(metadata=metadata, tier_reached=0))

    # Tier 1 filter. Search results below the maturity floor are rejected unless
    # they were user-supplied: keyword matches on abandoned personal repos used
    # to outrank established libraries. Cached repos are filtered too — a cached
    # junk repo is still junk. User-supplied repos are never hard-rejected on
    # language (the user chose them deliberately); the mismatch is scored
    # instead via technical_fit.
    tier1: list[FunnelCandidate] = []
    for candidate in candidates:
        if not candidate.passed:
            continue
        min_stars = None if candidate.user_supplied else 10
        ok, reasons = _metadata_eligible(
            candidate.metadata,
            budget.language,
            min_stars=min_stars,
            enforce_language=not candidate.user_supplied,
        )
        candidate.reasons.extend(reasons)
        candidate.tier_reached = 1
        if ok:
            tier1.append(candidate)
        else:
            candidate.passed = False
    outcome.tier_counts[TIER_NAMES[1]] = len(tier1)
    outcome.tier_counts["cache_hits"] = sum(1 for c in candidates if c.cache_hit)

    # Tier 2: bounded manifest/tree inspection (parallelized with semaphore).
    # Always prioritize user-supplied candidates so none are skipped due to budget.
    ordered_tier1 = sorted(tier1, key=lambda c: (0 if c.user_supplied else 1))
    tier2_batch: list[FunnelCandidate] = []
    for candidate in ordered_tier1:
        if budget.remaining_api_inspections <= 0 and not candidate.user_supplied:
            budget.notes.append("api inspection budget reached")
            break
        budget.used_api_inspections += 1
        tier2_batch.append(candidate)

    sem = asyncio.Semaphore(6)

    async def _run_tier2(cand: FunnelCandidate) -> None:
        async with sem:
            await _inspect_manifest(
                provider,
                cand,
                target_license=target_license,
                composition_strategy=composition_strategy,
                chassis=chassis,
            )
            cand.tier_reached = 2

    if tier2_batch:
        await asyncio.gather(*(_run_tier2(c) for c in tier2_batch))

    # Score all Tier 2 inspected candidates (including rejected ones for transparent reporting).
    module_terms = _terms(module)
    for candidate in tier2_batch:
        if surface_scorer is not None:
            candidate.score = surface_scorer(
                candidate.metadata, module, candidate.packages, candidate
            )
        elif scorer is not None:
            candidate.score = scorer(candidate.metadata, module, candidate.packages)
        else:
            candidate.score = {"total": 0.0, "chassis_alignment": candidate.chassis_alignment}
        if candidate.passed and candidate.integration and not candidate.integration.uses_reuse:
            candidate.reasons.append(
                "no reusable integration surface (API, package, SDK, service or source) detected"
            )

        # For user-supplied repositories that passed technical/chassis checks, verify
        # whether they actually contain usable domain/module overlap.
        if candidate.user_supplied and candidate.passed:
            functional_fit = float(candidate.score.get("functional_fit") or 0.0)
            tree_haystack = " ".join(candidate.tree_paths[:200]).lower()
            pkg_haystack = " ".join(
                [
                    str(candidate.package_json.get("name") or ""),
                    str(candidate.package_json.get("description") or ""),
                    " ".join(str(k) for k in (candidate.package_json.get("keywords") or [])),
                ]
            ).lower()
            path_or_pkg_match = any(
                term in tree_haystack or term in pkg_haystack for term in module_terms
            )
            if functional_fit <= 0.0 and not path_or_pkg_match and module_terms:
                candidate.passed = False
                candidate.reasons.append(
                    f"no matching capabilities or source files found for module '{module_name}'"
                )

    tier2 = [candidate for candidate in tier2_batch if candidate.passed]
    outcome.tier_counts[TIER_NAMES[2]] = len(tier2)

    tier2.sort(
        key=lambda c: (
            float(c.score.get("total", 0.0)) + (0.08 if c.user_supplied else 0.0),
            1 if c.user_supplied else 0,
            1 if (c.integration and c.integration.uses_reuse) else 0,
        ),
        reverse=True,
    )

    # Tier 3: targeted entry-point inspection for the shortlist (parallelized).
    tier3_batch: list[FunnelCandidate] = []
    for candidate in tier2[: min(budget.max_targeted_inspections, len(tier2))]:
        if budget.used_targeted_inspections >= budget.max_targeted_inspections:
            break
        budget.used_targeted_inspections += 1
        tier3_batch.append(candidate)
    # Guarantee any usable user-supplied repo also gets entry-point inspection.
    for candidate in tier2:
        if candidate.user_supplied and candidate not in tier3_batch:
            budget.used_targeted_inspections += 1
            tier3_batch.append(candidate)

    async def _run_tier3(cand: FunnelCandidate) -> None:
        async with sem:
            await _inspect_entrypoints(provider, cand)
            cand.tier_reached = 3

    if tier3_batch:
        await asyncio.gather(*(_run_tier3(c) for c in tier3_batch))
    tier3 = [candidate for candidate in tier3_batch if candidate.passed]
    outcome.tier_counts[TIER_NAMES[3]] = len(tier3)

    # Tier 4: clone approval for finalists only.
    clone_limit = max(0, min(budget.max_clones_per_module, 2))
    for candidate in tier3[:clone_limit]:
        candidate.clone_approved = True
        candidate.tier_reached = 4
        budget.used_clones += 1
        outcome.finalists.append(candidate.metadata.canonical_url)
    outcome.tier_counts[TIER_NAMES[4]] = len(outcome.finalists)

    outcome.candidates = candidates
    outcome.tier_counts["query_intents"] = dict(budget.query_intents)
    outcome.notes.extend(budget.notes)
    intent_summary = ",".join(sorted(budget.query_intents)) or "none"
    outcome.notes.append(
        f"queries={budget.used_queries} intents={intent_summary} "
        f"api_inspections={budget.used_api_inspections} "
        f"targeted={budget.used_targeted_inspections} clones={budget.used_clones}"
    )
    return outcome
