"""Tests for AI review presentation, user-supplied repos, discovery reasons, and product alignment."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from httpx import AsyncClient
from reforge_api.agents.planning import (
    PlanningAgent,
    infer_project_name,
    normalize_repository_urls,
)
from reforge_api.compatibility.app_generator import (
    _build_task_app_html,
    fallback_app_html,
    verify_and_align_app,
)
from reforge_api.providers.llm.fake import FakeLLMProvider

from tests.conftest import signup


class _PresentationStubLLM(FakeLLMProvider):
    name = "stub-gemini"

    async def complete_json(
        self,
        *,
        task: str,
        system: str,
        user: str,
        schema_hint: dict[str, Any] | None = None,
        max_tokens: int = 4096,
    ) -> dict[str, Any]:
        if task == "presentation":
            return {
                "project_title": "WASD Snake Arcade",
                "project_summary": (
                    "A classic grid-based arcade game where players steer a growing snake "
                    "using WASD controls to collect apples and chase high scores."
                ),
                "review_heading": "WASD Snake Arcade — Blueprint",
                "review_subheading": "Gameplay mechanics, controls, and scoring architecture ready for review.",
                "overview_heading": "Gameplay Vision",
                "requirements_heading": "Gameplay & Control Requirements",
                "requirements_subheading": "Input handling, growth mechanics, and win/loss conditions.",
                "modules_heading": "Game Engine & UI Modules",
                "modules_subheading": "Independent components powering rendering, input, and state.",
                "questions_heading": "Gameplay Decisions to Confirm",
                "risks_heading": "Arcade Physics & Edge Cases",
            }
        return await super().complete_json(
            task=task, system=system, user=user, schema_hint=schema_hint, max_tokens=max_tokens
        )


def test_infer_project_name_strips_conversational_filler() -> None:
    raw = "its for me I want a simple snake game where the snake moves around using wasd and collects apples to get bigger"
    title = infer_project_name(raw)
    assert title == "Snake Game"
    assert "Its For Me" not in title


def test_normalize_repository_urls_dedupes_and_expands_shorthand() -> None:
    urls = normalize_repository_urls(
        [
            "owner/my-repo",
            "https://github.com/owner/my-repo.git",
            "github.com/Other/Lib/",
            "https://example.invalid/fixtures/auth-module",
            "   ",
        ]
    )
    assert urls == [
        "https://github.com/owner/my-repo",
        "https://github.com/Other/Lib",
        "https://example.invalid/fixtures/auth-module",
    ]


async def test_planning_agent_generates_polished_presentation_and_preserves_user_repos() -> None:
    raw_idea = (
        "its for me I want a simple snake game where the snake moves around using wasd "
        "and collects apples to get bigger"
    )
    agent = PlanningAgent(_PresentationStubLLM())
    reqs = await agent.requirements(raw_idea)
    modules, deps = await agent.decomposition(raw_idea)
    arch = await agent.architecture(raw_idea, modules, {})
    presentation = await agent.presentation(idea=raw_idea, requirements=reqs, modules=modules)
    doc = agent.assemble(
        idea=raw_idea,
        constraints={},
        requirements=reqs,
        modules=modules,
        dependencies=deps,
        architecture=arch,
        questions=[],
        presentation=presentation,
        user_repositories=["owner/snake-engine"],
    )
    assert doc["project"]["name"] == "WASD Snake Arcade"
    assert doc["project"]["description"] != raw_idea
    assert doc["metadata"]["idea"] == raw_idea
    assert doc["metadata"]["presentation"]["review_heading"] == "WASD Snake Arcade — Blueprint"
    assert doc["metadata"]["presentation"]["requirements_heading"] == "Gameplay & Control Requirements"
    assert doc["metadata"]["user_repositories"] == ["https://github.com/owner/snake-engine"]


def test_snake_game_with_game_board_does_not_generate_todo_list() -> None:
    blueprint = {
        "project": {
            "name": "WASD Snake Arcade",
            "description": "Classic snake game on a 20x20 game board.",
        },
        "metadata": {
            "idea": "I want a simple snake game where the snake moves around using wasd and collects apples"
        },
        "modules": [
            {"id": "game-board", "name": "Game Board", "purpose": "Render the snake game board grid"},
            {"id": "controls", "name": "Controls", "purpose": "Handle WASD keyboard input"},
        ],
        "requirements": [
            {"id": "req-1", "statement": "Move the snake on the game board with WASD keys"},
            {"id": "req-2", "statement": "Spawn apples and grow the snake when eaten"},
        ],
    }
    page = fallback_app_html(
        project_name="WASD Snake Arcade",
        description="Classic snake game on a 20x20 game board.",
        blueprint_doc=blueprint,
    )
    assert 'data-reforge-template="snake-game"' in page
    assert "<canvas" in page
    assert "keydown" in page
    assert "taskForm" not in page
    assert "col-todo" not in page


async def test_product_verification_detects_mismatched_todo_page_and_auto_repairs(tmp_path: Path) -> None:
    ws = tmp_path / "snake-ws"
    (ws / "public").mkdir(parents=True)
    # Deliberately plant the wrong landing page (a To-Do Kanban board) for a Snake game!
    wrong_html = _build_task_app_html(project_name="Snake", description="Wrong template")
    (ws / "public" / "app.html").write_text(wrong_html, encoding="utf-8")
    (ws / "public" / "index.html").write_text(wrong_html, encoding="utf-8")
    # Real builds always ship a runnable REST server alongside the UI.
    (ws / "server.mjs").write_text(
        "import { createServer } from 'node:http';\n"
        "createServer((req, res) => { res.end('/api/game'); }).listen(4000);\n",
        encoding="utf-8",
    )

    blueprint = {
        "project": {
            "name": "WASD Snake Arcade",
            "description": "Grid-based snake game controlled with WASD keys.",
        },
        "metadata": {
            "idea": "I want a simple snake game where the snake moves around using wasd and collects apples to get bigger"
        },
        "modules": [
            {"id": "game-board", "name": "Game Board", "purpose": "Render the 20x20 snake canvas"},
            {"id": "input", "name": "WASD Controls", "purpose": "Process WASD keyboard movement"},
        ],
        "requirements": [
            {"id": "req-1", "statement": "Snake moves smoothly using WASD keys"},
            {"id": "req-2", "statement": "Collect apples to grow snake length and increase score"},
        ],
    }

    report = await verify_and_align_app(
        ws,
        project_name="WASD Snake Arcade",
        description="Grid-based snake game controlled with WASD keys.",
        blueprint_doc=blueprint,
        integrated_modules=["game-board", "input"],
        llm=FakeLLMProvider(),
    )
    assert report["auto_repaired"] is True
    assert report["satisfied"] is True
    assert report["alignment_score"] >= 0.7
    repaired_html = (ws / "public" / "app.html").read_text(encoding="utf-8")
    assert 'data-reforge-template="snake-game"' in repaired_html
    assert "<canvas" in repaired_html
    assert "taskForm" not in repaired_html


async def test_user_supplied_repos_integrated_and_rejected_with_reasons(client: AsyncClient) -> None:
    await signup(client, email="repos@example.com", password="strong-password-1")
    project = (
        await client.post(
            "/api/projects",
            json={
                "name": "Custom Repo Messenger",
                "description": "Messaging app with authentication",
                "target_license": "MIT",
            },
        )
    ).json()
    project_id = project["id"]

    # Supply 3 optional links during planning:
    # 1. Usable MIT auth repo (hidden fixture) -> should be evaluated, prioritized, selected & used!
    # 2. Chassis-conflict repo (express + prisma) -> should be rejected with clear chassis reason!
    # 3. Missing/unreachable link -> should be rejected with clear access error reason!
    plan_res = await client.post(
        f"/api/projects/{project_id}/planning/start",
        json={
            "idea": "its for me I want a messaging app with authentication and direct chat",
            "constraints": {"target_license": "MIT"},
            "repository_urls": [
                "https://example.invalid/fixtures/fixture-auth-module",
                "https://example.invalid/fixtures/fixture-chassis-conflict",
                "https://example.invalid/fixtures/does-not-exist",
            ],
        },
    )
    assert plan_res.status_code == 200, plan_res.text
    v1_id = plan_res.json()["blueprint_version_id"]

    bp = (await client.get(f"/api/blueprints/{v1_id}")).json()["document"]
    assert "Its For Me" not in bp["project"]["name"]
    assert bp["metadata"]["presentation"]["review_heading"]
    assert len(bp["metadata"]["user_repositories"]) == 3

    # Run discovery and inspect both usable & rejected user repos
    disc = await client.post(f"/api/blueprints/{v1_id}/discovery", json={})
    assert disc.status_code == 200, disc.text

    candidates = (await client.get(f"/api/projects/{project_id}/candidates")).json()
    by_name = {c["repository"]["name"]: c for c in candidates}

    assert "fixture-auth-module" in by_name
    assert by_name["fixture-auth-module"]["evidence"]["user_supplied"] is True
    assert by_name["fixture-auth-module"]["decision"] == "shortlisted"
    assert by_name["fixture-auth-module"]["module_id"] == "authentication"

    assert "fixture-chassis-conflict" in by_name
    assert by_name["fixture-chassis-conflict"]["decision"] == "rejected"
    assert by_name["fixture-chassis-conflict"]["evidence"]["user_supplied"] is True
    assert "rejected" in by_name["fixture-chassis-conflict"]["decision_reason"].lower()

    assert "does-not-exist" in by_name
    assert by_name["does-not-exist"]["decision"] == "rejected"
    assert by_name["does-not-exist"]["evidence"]["user_supplied"] is True
    assert "could not be accessed" in by_name["does-not-exist"]["decision_reason"].lower()

    # Approve the reuse-upgraded plan and run the full build -> verify the selected
    # repo records what was used & why, and runner-up rejected repos stay readable.
    approved_id = disc.json().get("blueprint_version_id") or v1_id
    assert (
        await client.post(f"/api/blueprints/{approved_id}/approve", json={"decision": "granted"})
    ).status_code == 200
    build = (
        await client.post(f"/api/projects/{project_id}/builds", json={"auto_start": False})
    ).json()
    run_res = await client.post(f"/api/builds/{build['id']}/run")
    assert run_res.status_code == 200, run_res.text
    finished = run_res.json()
    assert finished["status"] == "completed"
    assert finished["stages"]["product_verification"]["status"] == "completed"

    post_candidates = (await client.get(f"/api/projects/{project_id}/candidates")).json()
    selected_auth = [
        c for c in post_candidates if c["module_id"] == "authentication" and c["decision"] == "selected"
    ]
    assert len(selected_auth) == 1
    winner = selected_auth[0]
    assert winner["evidence"].get("usage_summary")
    assert winner["evidence"].get("used_files")
    assert winner["evidence"].get("why_selected")

    rejected_auth = [
        c for c in post_candidates if c["module_id"] == "authentication" and c["decision"] == "rejected"
    ]
    assert len(rejected_auth) >= 1
    for item in rejected_auth:
        assert item["decision_reason"]
        assert "cand_" not in item["decision_reason"]
