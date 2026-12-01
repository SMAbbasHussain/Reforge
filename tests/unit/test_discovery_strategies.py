"""Part 2.1 gate: multi-intent search strategies and reuse-surface priority."""

from __future__ import annotations

from pathlib import Path

from reforge_api.discovery.funnel import FunnelBudget, run_funnel
from reforge_api.discovery.strategies import (
    SearchIntent,
    generate_search_strategies,
    search_fields_for,
)
from reforge_api.discovery.surfaces import (
    SurfaceKind,
    choose_integration,
    composition_fit,
    declared_strategy_satisfied,
    detect_surfaces,
    surface_score,
)
from reforge_api.providers.github import (
    FixtureRepositoryProvider,
    GitHubProvider,
    RepositorySearchQuery,
)
from reforge_api.settings import Settings
from reforge_blueprint_schema import TargetChassis

FIXTURES = Path("tests/fixtures/repos")

MODULE = {
    "id": "authentication",
    "name": "Authentication",
    "purpose": "session authentication",
    "responsibilities": ["login and session management", "token rotation"],
    "composition_strategy": "extract",
}


def _scorer(_metadata, _module, _packages):
    return {"total": 0.5, "chassis_alignment": 1.0}


def test_strategies_cover_independent_intents_within_budget() -> None:
    strategies = generate_search_strategies(
        MODULE,
        language="typescript",
        framework="nextjs-app-router",
        max_strategies=6,
    )
    assert len(strategies) == 6
    assert len({strategy.query.lower() for strategy in strategies}) == 6
    intents = {strategy.intent for strategy in strategies}
    assert SearchIntent.CAPABILITY in intents
    assert SearchIntent.PACKAGE in intents
    assert SearchIntent.API_SERVICE in intents
    assert SearchIntent.FRAMEWORK in intents
    nextjs_queries = [item.query for item in strategies if item.intent is SearchIntent.FRAMEWORK]
    assert any("next.js" in query for query in nextjs_queries)
    assert all(strategy.rationale for strategy in strategies)


def test_strategy_budget_zero_yields_no_queries_and_deduplicates() -> None:
    assert generate_search_strategies(MODULE, max_strategies=0) == []
    strategies = generate_search_strategies(
        {"name": "Messaging", "responsibilities": ["Message service"]},
        max_strategies=20,
    )
    queries = [strategy.query.lower() for strategy in strategies]
    assert len(queries) == len(set(queries))


def test_detect_package_sdk_and_source_surfaces() -> None:
    surfaces = detect_surfaces(
        package_json={
            "name": "auth-lite",
            "version": "1.2.0",
            "main": "dist/index.js",
            "types": "dist/index.d.ts",
        },
        tree_paths=["src/index.ts", "src/session.ts", "README.md"],
        readme_text="Install with npm install auth-lite",
    )
    kinds = [surface.kind for surface in surfaces]
    assert kinds[0] is SurfaceKind.SDK
    assert SurfaceKind.SOURCE in kinds
    choice = choose_integration(surfaces, "extract")
    assert choice.mode == "sdk"
    assert choice.strategy == "package"
    assert choice.priority == 2
    assert "auth-lite" in choice.rationale


def test_hosted_api_outranks_package_and_requires_credentials() -> None:
    surfaces = detect_surfaces(
        package_json={"name": "acme-auth", "version": "1.0.0", "main": "index.js"},
        tree_paths=["openapi.yaml", "src/index.ts"],
        readme_text="Authenticate against https://api.acme.com/v1 with an API key.",
    )
    assert surfaces[0].kind is SurfaceKind.HOSTED_API
    choice = choose_integration(surfaces, "package")
    assert choice.mode == "hosted_api"
    assert choice.priority == 1
    assert choice.strategy == "adapt_pattern"
    assert choice.requires_credentials is True
    assert "https://api.acme.com/v1" in choice.rationale
    assert surface_score(surfaces) > surface_score(
        detect_surfaces(package_json={"name": "x", "version": "1.0.0"}, tree_paths=["src/x.ts"])
    )


def test_deployable_service_is_integrated_as_a_service_not_rewritten() -> None:
    surfaces = detect_surfaces(
        package_json={"name": "auth-server", "version": "2.0.0", "private": True},
        tree_paths=["Dockerfile", "src/server.ts", "src/routes.ts"],
    )
    choice = choose_integration(surfaces, "extract")
    assert choice.kind is SurfaceKind.SERVICE
    assert choice.mode == "service"
    assert choice.deployable is True
    assert "deploy" in choice.rationale.lower()


def test_no_surface_falls_back_to_generation() -> None:
    surfaces = detect_surfaces(package_json={}, tree_paths=[], readme_text="")
    assert surfaces == []
    choice = choose_integration(surfaces, "generate")
    assert choice.kind is None
    assert choice.strategy == "generate"
    assert composition_fit("generate", choice) == 0.2
    satisfied, reason = declared_strategy_satisfied("package", surfaces)
    assert not satisfied and "installable package" in reason


def test_declared_strategy_is_checked_against_available_surfaces() -> None:
    source_only = detect_surfaces(tree_paths=["src/index.ts"])
    satisfied, reason = declared_strategy_satisfied("package", source_only)
    assert not satisfied and "requires an installable package" in reason
    satisfied, _ = declared_strategy_satisfied("extract", source_only)
    assert satisfied
    with_package = detect_surfaces(
        package_json={"name": "pkg", "version": "1.0.0", "main": "index.js"},
        tree_paths=["src/index.ts"],
    )
    assert declared_strategy_satisfied("package", with_package)[0]
    # A package surface is at least as reusable as the declared extract tier.
    assert composition_fit("extract", choose_integration(with_package, "extract")) == 1.0
    # Source is reusable but a package surface outranks it for a package tier.
    assert composition_fit("package", choose_integration(source_only, "package")) < 1.0


async def test_github_search_query_carries_intent_scope_and_topics(monkeypatch) -> None:
    provider = GitHubProvider(Settings(github_token="token", github_api_base="https://api.github.com"))
    captured: dict[str, object] = {}

    async def fake_get(_path, *, params=None, **_kwargs):
        captured.update(params or {})
        return {"items": []}

    monkeypatch.setattr(provider, "_get", fake_get)
    await provider.search_repositories(
        RepositorySearchQuery(
            query="authentication",
            language="typescript",
            in_fields=search_fields_for(SearchIntent.CAPABILITY),
            topics=("authentication", "session management"),
        )
    )
    await provider.aclose()
    qualifiers = str(captured["q"])
    assert "in:name,description,readme" in qualifiers
    assert "topic:authentication" in qualifiers
    assert "topic:session-management" in qualifiers
    assert "language:typescript" in qualifiers


async def test_funnel_records_reuse_surfaces_and_recommended_integration() -> None:
    provider = FixtureRepositoryProvider(FIXTURES)
    metadata = await provider.get_repository("repo-fixture-auth-module")
    outcome = await run_funnel(
        provider=provider,
        module=MODULE,
        budget=FunnelBudget(max_queries=0),
        target_license="MIT",
        composition_strategy="extract",
        chassis=TargetChassis(),
        cached=[metadata],
        scorer=_scorer,
    )
    candidate = outcome.candidates[0]
    kinds = {surface.kind for surface in candidate.surfaces}
    assert SurfaceKind.SOURCE in kinds
    assert SurfaceKind.PACKAGE in kinds
    assert candidate.integration is not None
    assert candidate.integration.strategy == "package"
    payload = outcome.as_dict()["candidates"][0]
    assert payload["surfaces"]
    assert payload["integration"]["mode"] == "package"
