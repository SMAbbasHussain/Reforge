"""Unit tests for IntegratorAgent (bounded repair) and ReviewerAgent (independent review)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from reforge_api.agents.contracts import IntegratorInput, ReviewerInput
from reforge_api.agents.integrator import (
    IntegratorAgent,
    apply_safe_file_edits,
    gather_workspace_context,
)
from reforge_api.agents.reviewer import ReviewerAgent
from reforge_api.providers.llm.fake import FakeLLMProvider


class _PatchLLM(FakeLLMProvider):
    def __init__(self, payload: dict[str, Any]) -> None:
        super().__init__()
        self._payload = payload

    async def complete_json(
        self,
        *,
        task: str,
        system: str,
        user: str,
        schema_hint: dict[str, Any] | None = None,
        max_tokens: int = 4096,
    ) -> dict[str, Any]:
        if task == "repair":
            return self._payload
        return await super().complete_json(
            task=task, system=system, user=user, schema_hint=schema_hint, max_tokens=max_tokens
        )


def test_apply_safe_file_edits_blocks_traversal_and_denied_dirs(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    changed = apply_safe_file_edits(
        ws,
        [
            {"path": "src/index.ts", "content": "export const ok = true;\n"},
            {"path": "../escape.ts", "content": "evil"},
            {"path": "/abs/escape.ts", "content": "evil"},
            {"path": ".git/config", "content": "evil"},
            {"path": "node_modules/pkg/index.js", "content": "evil"},
        ],
    )
    assert changed == ["src/index.ts"]
    assert (ws / "src" / "index.ts").read_text(encoding="utf-8") == "export const ok = true;\n"
    assert not (tmp_path / "escape.ts").exists()
    assert not (ws / ".git" / "config").exists()
    assert not (ws / "node_modules").exists()


async def test_integrator_agent_gathers_context_applies_fix_and_writes_patch(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    (ws / "src").mkdir(parents=True)
    (ws / "package.json").write_text('{"name": "demo"}', encoding="utf-8")
    (ws / "src" / "index.ts").write_text("export const broken: number = 'oops';\n", encoding="utf-8")

    context = gather_workspace_context(ws)
    assert "package.json" in context
    assert "src/index.ts" in context

    llm = _PatchLLM(
        {
            "patch": "--- a/src/index.ts\n+++ b/src/index.ts\n@@ -1 +1 @@\n-oops\n+42",
            "file_edits": [{"path": "src/index.ts", "content": "export const broken: number = 42;\n"}],
            "explanation": "Fixed type mismatch on broken constant.",
        }
    )
    agent = IntegratorAgent(llm)
    output = await agent.repair(
        IntegratorInput(
            project_id="prj_1",
            module_id="workspace",
            objective="Fix typecheck error",
            composition_strategy="extract",
            workspace_path=str(ws),
            error_report="TS2322: Type 'string' is not assignable to type 'number'.",
            canonical_models=["User"],
            attempt=1,
        )
    )
    assert output.converged is True
    assert output.changed_paths == ["src/index.ts"]
    assert (ws / "src" / "index.ts").read_text(encoding="utf-8") == "export const broken: number = 42;\n"
    # Even without a pre-existing provenance/ dir, repair patch is safely created
    assert (ws / "provenance" / "repair.patch").is_file()
    assert (ws / "provenance" / "repair-attempt-1.patch").is_file()


async def test_reviewer_agent_passes_clean_workspace(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    (ws / "src").mkdir(parents=True)
    (ws / "package.json").write_text(
        json.dumps({"name": "clean-app", "dependencies": {"zod": "^3.23.0", "drizzle-orm": "^0.36.0"}}),
        encoding="utf-8",
    )
    (ws / "src" / "index.ts").write_text("export const version = '1.0.0';\n", encoding="utf-8")
    (ws / "THIRD_PARTY_NOTICES.md").write_text(
        "# Third-party notices\n\n## https://example.invalid/fixtures/auth-module\n",
        encoding="utf-8",
    )
    manifest = {
        "files": [
            {
                "repository": "https://example.invalid/fixtures/auth-module",
                "commit_sha": "abc12345",
                "destination_path": "src/modules/auth/index.ts",
            }
        ],
        "validation": {"build_passed": True},
    }
    reviewer = ReviewerAgent(FakeLLMProvider())
    result = await reviewer.review(
        ReviewerInput(
            project_id="prj_1",
            objective="Review final output",
            workspace_path=str(ws),
            build_manifest=manifest,
            target_chassis={},
        )
    )
    assert result.verdict == "pass"
    assert result.attribution_complete is True
    assert result.architecture_conformant is True
    assert result.findings == []


async def test_reviewer_agent_flags_missing_notices_chassis_conflict_and_secrets(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    (ws / "src").mkdir(parents=True)
    # Conflicting ORM (prisma) when default chassis expects drizzle
    (ws / "package.json").write_text(
        json.dumps({"name": "bad-app", "dependencies": {"@prisma/client": "^5.0.0"}}),
        encoding="utf-8",
    )
    # Leaked secret pattern
    (ws / "src" / "leak.ts").write_text(
        "export const key = 'AKIA1234567890ABCDEF';\n", encoding="utf-8"
    )
    manifest = {
        "files": [
            {
                "repository": "https://example.invalid/fixtures/auth-module",
                "commit_sha": "abc12345",
                "destination_path": "src/modules/auth/index.ts",
            }
        ],
        "validation": {"build_passed": True},
    }
    reviewer = ReviewerAgent(FakeLLMProvider())
    result = await reviewer.review(
        ReviewerInput(
            project_id="prj_1",
            objective="Review final output",
            workspace_path=str(ws),
            build_manifest=manifest,
            target_chassis={},
        )
    )
    assert result.verdict == "fail"
    assert result.attribution_complete is False
    assert result.architecture_conformant is False
    categories = {finding.category for finding in result.findings}
    assert {"attribution", "architecture", "security"}.issubset(categories)
