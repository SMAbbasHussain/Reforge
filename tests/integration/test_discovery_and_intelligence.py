"""Phase 3/4 gate: candidates with evidence, commit-pinned intelligence, reuse."""

from __future__ import annotations

from httpx import AsyncClient
from reforge_api.domain.models import (
    Project,
    Repository,
    RepositoryAnalysis,
    RepositorySnapshot,
)
from reforge_api.intelligence.analysis import analyze_snapshot
from reforge_api.intelligence.freshness import revalidate_snapshot
from reforge_api.intelligence.retrieval import hybrid_search
from reforge_api.intelligence.snapshots import acquire_snapshot, read_snapshot_files
from reforge_api.providers.github import FixtureRepositoryProvider
from reforge_api.providers.llm import get_llm_provider
from sqlalchemy import select

from tests.support import approve_blueprint, create_project, plan_project, signup


async def test_discovery_ranks_multiple_candidates_with_evidence(client: AsyncClient):
    await signup(client)
    project = await create_project(client)
    planned = await plan_project(client, project["id"])
    await approve_blueprint(client, planned["blueprint_version_id"])

    response = await client.post(
        f"/api/blueprints/{planned['blueprint_version_id']}/discovery", json={}
    )
    assert response.status_code == 200, response.text
    summary = response.json()
    assert summary["modules"]["authentication"]
    assert summary["budgets"]["authentication"]["queries"] <= 6

    candidates = await client.get(
        f"/api/projects/{project['id']}/candidates", params={"module_id": "authentication"}
    )
    assert candidates.status_code == 200
    rows = candidates.json()
    assert len(rows) >= 3
    assert {row["repository"]["name"] for row in rows} >= {"auth-module", "auth-lite", "auth-sessions"}
    assert [row["rank"] for row in rows] == sorted(row["rank"] for row in rows)
    expected_decisions = {
        "auth-module": "shortlisted",
        "auth-lite": "shortlisted",
        "auth-sessions": "needs_review",
    }
    for row in rows:
        assert "total" in row["scores"]
        assert "chassis_alignment" in row["scores"]
        assert row["evidence"]["url"]
        assert row["evidence"]["funnel_tier"] >= 2
        name = row["repository"]["name"]
        if name in expected_decisions:
            assert row["decision"] == expected_decisions[name]
    auth_rows = {
        row["repository"]["name"]: row
        for row in rows
        if row["repository"]["name"] in expected_decisions
    }
    assert set(auth_rows) == set(expected_decisions)
    assert auth_rows["auth-module"]["evidence"]["funnel_tier"] == 4
    assert auth_rows["auth-lite"]["evidence"]["funnel_tier"] == 3
    assert auth_rows["auth-sessions"]["evidence"]["funnel_tier"] == 3
    assert auth_rows["auth-sessions"]["evidence"]["license_decision"]["requires_approval"] is True
    assert auth_rows["auth-module"]["evidence"]["license_decision"]["requires_approval"] is False
    assert auth_rows["auth-module"]["evidence"]["clone_approved"] is True
    assert auth_rows["auth-lite"]["evidence"]["clone_approved"] is False
    assert auth_rows["auth-sessions"]["evidence"]["clone_approved"] is False
    assert rows[0]["repository"]["license_spdx"] == "MIT"


async def test_discovery_shortlists_mit_fixture_exactly(client: AsyncClient):
    await signup(client, "shortlist@example.com")
    project = await create_project(client)
    planned = await plan_project(client, project["id"])
    await approve_blueprint(client, planned["blueprint_version_id"])

    response = await client.post(
        f"/api/blueprints/{planned['blueprint_version_id']}/discovery", json={}
    )
    assert response.status_code == 200, response.text
    rows = (
        await client.get(
            f"/api/projects/{project['id']}/candidates",
            params={"module_id": "authentication"},
        )
    ).json()
    auth_lite = next(row for row in rows if row["repository"]["name"] == "auth-lite")
    assert auth_lite["repository"]["license_spdx"] == "MIT"
    assert auth_lite["decision"] == "shortlisted"
    assert auth_lite["evidence"]["funnel_tier"] == 3
    assert auth_lite["evidence"]["license_decision"]["allowed"] is True
    assert auth_lite["evidence"]["license_decision"]["requires_approval"] is False


async def test_discovery_does_not_clone_or_analyse(client: AsyncClient, session):
    await signup(client)
    project = await create_project(client)
    planned = await plan_project(client, project["id"])
    await approve_blueprint(client, planned["blueprint_version_id"])
    await client.post(f"/api/blueprints/{planned['blueprint_version_id']}/discovery", json={})

    snapshots = (await session.execute(select(RepositorySnapshot))).scalars().all()
    analyses = (await session.execute(select(RepositoryAnalysis))).scalars().all()
    assert snapshots == []
    assert analyses == []


async def test_snapshot_analysis_retrieval_and_reuse(client: AsyncClient, session, settings_env):
    await signup(client)
    project = await create_project(client)
    planned = await plan_project(client, project["id"])
    await approve_blueprint(client, planned["blueprint_version_id"])
    await client.post(f"/api/blueprints/{planned['blueprint_version_id']}/discovery", json={})

    repository_row = (
        await session.execute(select(Repository).where(Repository.name == "auth-module"))
    ).scalar_one()
    project_row = await session.get(Project, project["id"])
    provider = FixtureRepositoryProvider(settings_env.fixture_repos_dir)

    snapshot = await acquire_snapshot(
        session, project=project_row, repository=repository_row, provider=provider
    )
    await session.commit()
    assert len(snapshot.commit_sha) == 64
    assert snapshot.file_count >= 3
    assert snapshot.snapshot_location.startswith("snapshots/")

    files = await read_snapshot_files(snapshot)
    assert "src/index.ts" in files
    assert ".reforge.json" not in files

    llm = get_llm_provider()
    analysis = await analyze_snapshot(
        session, project=project_row, repository=repository_row, snapshot=snapshot, llm=llm
    )
    await session.commit()
    assert "typescript" in analysis.languages
    assert analysis.license_findings["spdx"] == "MIT"
    assert analysis.entry_points
    assert analysis.dependencies == []

    reused = await analyze_snapshot(
        session, project=project_row, repository=repository_row, snapshot=snapshot, llm=llm
    )
    assert reused.id == analysis.id
    rows = (
        await session.execute(
            select(RepositoryAnalysis).where(RepositoryAnalysis.snapshot_id == snapshot.id)
        )
    ).scalars().all()
    assert len(rows) == 1

    hits = await hybrid_search(
        session, query="session token expiry", snapshot_ids=[snapshot.id], llm=llm
    )
    assert hits
    assert any("session" in hit.path.lower() or "session" in hit.snippet.lower() for hit in hits)

    freshness = await revalidate_snapshot(
        session, provider=provider, repository=repository_row, snapshot=snapshot
    )
    assert freshness["fresh"] is True
    assert freshness["head_sha"] == snapshot.commit_sha


async def test_analysis_is_exposed_over_the_api(client: AsyncClient, session, settings_env):
    await signup(client)
    project = await create_project(client)
    planned = await plan_project(client, project["id"])
    await approve_blueprint(client, planned["blueprint_version_id"])
    await client.post(f"/api/blueprints/{planned['blueprint_version_id']}/discovery", json={})

    repository_row = (
        await session.execute(select(Repository).where(Repository.name == "auth-module"))
    ).scalar_one()
    project_row = await session.get(Project, project["id"])
    provider = FixtureRepositoryProvider(settings_env.fixture_repos_dir)
    snapshot = await acquire_snapshot(
        session, project=project_row, repository=repository_row, provider=provider
    )
    await analyze_snapshot(
        session,
        project=project_row,
        repository=repository_row,
        snapshot=snapshot,
        llm=get_llm_provider(),
    )
    await session.commit()

    repos = await client.get(f"/api/repositories/{repository_row.id}")
    assert repos.status_code == 200
    assert repos.json()["name"] == "auth-module"

    snapshots = await client.get(f"/api/repositories/{repository_row.id}/snapshots")
    assert snapshots.json()[0]["commit_sha"] == snapshot.commit_sha

    analysis = await client.get(f"/api/repositories/{repository_row.id}/analysis")
    assert analysis.status_code == 200
    assert analysis.json()["license_findings"]["spdx"] == "MIT"

    search = await client.post(
        "/api/retrieval/search", json={"query": "createSession", "snapshot_id": snapshot.id}
    )
    assert search.status_code == 200
    assert search.json()["hits"]
