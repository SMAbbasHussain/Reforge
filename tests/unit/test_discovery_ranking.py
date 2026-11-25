"""Phase 3 gate: eligibility filters, dedupe, weighted ranking, budgets."""

from __future__ import annotations

from reforge_api.agents.discovery import (
    DiscoveryBudget,
    build_queries,
    dedupe,
    eligibility,
    score_candidate,
)
from reforge_api.providers.github import RepositoryMetadata


def candidate(**overrides) -> RepositoryMetadata:
    payload = {
        "provider": "github",
        "provider_repository_id": "1",
        "owner": "acme",
        "name": "auth-module",
        "canonical_url": "https://example.invalid/acme/auth-module",
        "description": "authentication and session management",
        "license_spdx": "MIT",
        "stars": 100,
        "size_kb": 400,
        "language": "TypeScript",
        "pushed_at": "2026-10-01T00:00:00Z",
    }
    payload.update(overrides)
    return RepositoryMetadata(**payload)


def test_dedupe_prefers_one_entry_per_repository_and_drops_forks():
    upstream = candidate()
    fork = candidate(
        provider_repository_id="2",
        canonical_url="https://example.invalid/fork/auth-module",
        fork=True,
        parent_url=upstream.canonical_url,
    )
    duplicate = candidate(provider_repository_id="1")
    result = dedupe([upstream, fork, duplicate])
    assert len(result) == 1
    assert result[0].canonical_url == upstream.canonical_url


def test_eligibility_rejects_archived_oversized_and_denied_licenses():
    assert eligibility(candidate(), language="typescript")[0]
    ok, reasons = eligibility(candidate(archived=True), language="typescript")
    assert not ok and "archived" in reasons[0]
    ok, reasons = eligibility(candidate(license_spdx="GPL-3.0-only"), language="typescript")
    assert not ok and "not reusable" in reasons[0]
    ok, reasons = eligibility(candidate(size_kb=500_000), language="typescript")
    assert not ok and "size limit" in reasons[0]


def test_unknown_license_is_eligible_but_flagged():
    ok, _ = eligibility(candidate(license_spdx=None), language="typescript")
    assert ok
    scored = score_candidate(candidate(license_spdx=None), {"id": "authentication", "name": "Authentication"})
    assert scored["license_status"] < 0.5
    assert scored["evidence"]["license_status"] == "unknown"


def test_matching_candidate_scores_higher_and_weights_are_applied():
    module = {
        "id": "authentication",
        "name": "Authentication",
        "purpose": "login and session management",
        "responsibilities": ["login", "session"],
    }
    good = score_candidate(candidate(), module, language="typescript")
    poor = score_candidate(
        candidate(description="unrelated graph rendering", name="chart"), module, language="python"
    )
    assert good["total"] > poor["total"]
    assert set(good["evidence"]) >= {"matched_terms", "license_status", "url"}


def test_query_generation_respects_budget_and_deduplicates():
    queries = build_queries({"name": "Authentication", "responsibilities": ["Login"]}, 3)
    assert len(queries) == 3
    assert len(set(queries)) == 3


def test_budget_stops_after_query_limit():
    budget = DiscoveryBudget(max_queries_per_module=2)
    budget.record_query()
    assert budget.can_query()
    budget.record_query()
    assert not budget.can_query()
    assert any("budget" in note for note in budget.notes)
