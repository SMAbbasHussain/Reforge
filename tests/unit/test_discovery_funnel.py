"""Progressive discovery funnel gate (ADR 0009)."""

from __future__ import annotations

from pathlib import Path

import pytest
from reforge_api.discovery.funnel import FunnelBudget, run_funnel
from reforge_api.providers.github import FixtureRepositoryProvider
from reforge_blueprint_schema import TargetChassis

FIXTURES = Path("tests/fixtures/repos")
AUTH_MODULE = {
    "id": "authentication",
    "name": "Authentication",
    "purpose": "session authentication",
    "responsibilities": ["authentication"],
}


def scorer(_metadata, _module, _packages):
    return {"total": 0.8, "chassis_alignment": 1.0}


async def fixture_provider() -> FixtureRepositoryProvider:
    return FixtureRepositoryProvider(FIXTURES)


async def test_cloning_is_gated_to_one_finalist_and_tiers_are_recorded():
    provider = await fixture_provider()
    cached = [
        await provider.get_repository(identifier)
        for identifier in (
            "repo-fixture-auth-module",
            "repo-fixture-messaging-module",
            "repo-fixture-unlicensed-module",
        )
    ]
    budget = FunnelBudget(max_queries=0, max_api_inspections=10, max_clones_per_module=1)
    outcome = await run_funnel(
        provider=provider,
        module=AUTH_MODULE,
        budget=budget,
        target_license="MIT",
        composition_strategy="extract",
        chassis=TargetChassis(),
        cached=cached,
        scorer=scorer,
    )
    assert len(outcome.candidates) == 3
    assert len(outcome.finalists) == 1
    assert sum(1 for item in outcome.candidates if item.clone_approved) == 1
    assert outcome.tier_counts["metadata_search"] == 3
    assert outcome.tier_counts["manifest_inspection"] == 3
    assert outcome.tier_counts["entrypoint_inspection"] == 3
    assert outcome.tier_counts["clone_finalist"] == 1
    assert all(item.files_inspected for item in outcome.candidates)


async def test_api_and_targeted_budgets_bound_expensive_inspection():
    provider = await fixture_provider()
    cached = [
        await provider.get_repository(identifier)
        for identifier in (
            "repo-fixture-auth-module",
            "repo-fixture-messaging-module",
            "repo-fixture-unlicensed-module",
        )
    ]
    budget = FunnelBudget(
        max_queries=0,
        max_api_inspections=1,
        max_targeted_inspections=1,
        max_clones_per_module=0,
    )
    outcome = await run_funnel(
        provider=provider,
        module=AUTH_MODULE,
        budget=budget,
        target_license="MIT",
        composition_strategy="extract",
        chassis=TargetChassis(),
        cached=cached,
        scorer=scorer,
    )
    assert budget.used_api_inspections == 1
    assert outcome.tier_counts["manifest_inspection"] == 1
    assert outcome.finalists == []
    assert "api inspection budget reached" in outcome.notes


async def test_conflicting_chassis_is_rejected_before_any_clone():
    provider = await fixture_provider()
    cached = [await provider.get_repository("repo-fixture-chassis-conflict")]
    budget = FunnelBudget(max_queries=0, max_clones_per_module=1)
    outcome = await run_funnel(
        provider=provider,
        module=AUTH_MODULE,
        budget=budget,
        target_license="MIT",
        composition_strategy="extract",
        chassis=TargetChassis(),
        cached=cached,
        scorer=scorer,
    )
    candidate = outcome.candidates[0]
    assert not candidate.passed
    assert not candidate.clone_approved
    assert candidate.chassis_alignment == 0.5  # two competing layers
    assert {conflict["kind"] for conflict in candidate.chassis_conflicts} == {"http", "orm"}
    assert outcome.finalists == []


async def test_unlicensed_candidate_requires_approval_without_blocking_the_funnel():
    provider = await fixture_provider()
    cached = [await provider.get_repository("repo-fixture-unlicensed-module")]
    budget = FunnelBudget(max_queries=0)
    outcome = await run_funnel(
        provider=provider,
        module=AUTH_MODULE,
        budget=budget,
        target_license="MIT",
        composition_strategy="extract",
        chassis=TargetChassis(),
        cached=cached,
        scorer=scorer,
    )
    candidate = outcome.candidates[0]
    assert candidate.license_decision is not None
    assert candidate.license_decision.requires_approval
    assert not candidate.license_decision.allowed
    assert candidate.clone_approved


@pytest.mark.parametrize("limit", [0, 1, 2, 5])
async def test_clone_limit_never_exceeds_two(limit: int):
    provider = await fixture_provider()
    cached = [
        await provider.get_repository(identifier)
        for identifier in (
            "repo-fixture-auth-module",
            "repo-fixture-messaging-module",
        )
    ]
    outcome = await run_funnel(
        provider=provider,
        module=AUTH_MODULE,
        budget=FunnelBudget(max_queries=0, max_clones_per_module=limit),
        target_license="MIT",
        composition_strategy="extract",
        chassis=TargetChassis(),
        cached=cached,
        scorer=scorer,
    )
    assert len(outcome.finalists) == min(limit, 2)
