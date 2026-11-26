"""Integration tests for bounded IntegratorAgent repair loop, ReviewerAgent, and all 4 composition strategies."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from reforge_api.domain.approvals import decide, request_approval
from reforge_api.domain.artifacts import read_artifact
from reforge_api.domain.blueprints import create_version
from reforge_api.domain.enums import AgentType, ApprovedStage, BuildStatus, ProjectStatus
from reforge_api.domain.models import AgentTask, Artifact
from reforge_api.domain.projects import create_project, transition_project
from reforge_api.execution.sandbox import FakeSandbox, SandboxResult
from reforge_api.providers.llm.fake import FakeLLMProvider
from reforge_api.security.policies import SandboxPhase
from reforge_api.workflows.build import run_build, start_build
from sqlalchemy import select


class _FlakyValidationSandbox(FakeSandbox):
    """Fails the first N build/typecheck checks until the repair edit marker exists."""

    def __init__(self, *, require_marker: bool = True, fail_forever: bool = False) -> None:
        super().__init__()
        self.require_marker = require_marker
        self.fail_forever = fail_forever
        self.build_calls = 0

    async def run(
        self,
        argv: list[str],
        *,
        workspace: Path,
        timeout: int | None = None,  # noqa: ASYNC109
        phase: str = SandboxPhase.BUILD_AND_TEST,
    ) -> SandboxResult:
        if argv[:2] in (["npm", "run"], ["npx", "tsc"]) and phase == SandboxPhase.BUILD_AND_TEST:
            self.build_calls += 1
            if self.fail_forever:
                return SandboxResult(
                    exit_code=1,
                    stdout="",
                    stderr="TS2322: synthetic persistent type error",
                    duration_ms=10,
                    command=list(argv),
                    phase=phase,
                )
            marker = workspace / "src" / "repair_ok.ts"
            if self.require_marker and not marker.exists():
                return SandboxResult(
                    exit_code=1,
                    stdout="",
                    stderr="TS2307: Cannot find module './repair_ok'",
                    duration_ms=10,
                    command=list(argv),
                    phase=phase,
                )
        return await super().run(argv, workspace=workspace, timeout=timeout, phase=phase)


class _SelfHealingRepairLLM(FakeLLMProvider):
    """Emits a file edit on attempt 2 so we prove multi-attempt bounded repair convergence."""

    def __init__(self) -> None:
        super().__init__()
        self.repair_calls = 0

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
            self.repair_calls += 1
            if self.repair_calls == 1:
                return {
                    "patch": "attempt 1 diagnosis only",
                    "file_edits": [],
                    "explanation": "First pass narrowed down missing module.",
                }
            return {
                "patch": "added src/repair_ok.ts",
                "file_edits": [{"path": "src/repair_ok.ts", "content": "export const ok = true;\n"}],
                "explanation": "Created missing repair_ok module.",
            }
        return await super().complete_json(
            task=task, system=system, user=user, schema_hint=schema_hint, max_tokens=max_tokens
        )


def _four_strategy_blueprint() -> dict[str, Any]:
    return {
        "schema_version": "1.1",
        "project": {
            "name": "Four Strategy App",
            "description": "Exercises package, extract, adapt_pattern, and generate",
            "targets": ["web"],
            "constraints": {},
        },
        "target_license": "MIT",
        "requirements": [
            {
                "id": "req-1",
                "type": "functional",
                "statement": "Users sign in and exchange messages",
                "priority": "must",
                "acceptance_criteria": [{"id": "ac-1", "statement": "Auth and messaging work"}],
                "source": "user",
                "confidence": 0.9,
            }
        ],
        "modules": [
            {
                "id": "authentication",
                "name": "Authentication",
                "purpose": "Registration, login, sessions",
                "responsibilities": ["Registration", "Login"],
                "provides": ["SessionService"],
                "requires": [],
                "composition_strategy": "extract",
                "package_dependencies": [],
            },
            {
                "id": "cache",
                "name": "Cache",
                "purpose": "Redis caching adapter",
                "responsibilities": ["Cache"],
                "provides": ["CacheService"],
                "requires": [],
                "composition_strategy": "package",
                "package_dependencies": ["ioredis"],
            },
            {
                "id": "messaging",
                "name": "Messaging",
                "purpose": "Direct messaging adapted to target chassis",
                "responsibilities": ["Direct messages"],
                "provides": ["MessageService"],
                "requires": ["SessionService"],
                "composition_strategy": "adapt_pattern",
                "package_dependencies": [],
            },
            {
                "id": "analytics",
                "name": "Analytics",
                "purpose": "Native generated analytics module",
                "responsibilities": ["Metrics"],
                "provides": ["AnalyticsService"],
                "requires": [],
                "composition_strategy": "generate",
                "package_dependencies": [],
            },
        ],
        "module_dependencies": [
            {
                "source_module_id": "messaging",
                "target_module_id": "authentication",
                "dependency_type": "runtime",
                "reason": "messaging requires auth",
            }
        ],
        "architecture": {
            "stack": {"language": "typescript", "runtime": "node", "package_manager": "npm"},
            "directory_structure": ["src/modules", "src/contracts", "src/shared", "tests"],
            "data_models": ["User", "Message"],
            "interfaces": ["SessionService", "CacheService", "MessageService", "AnalyticsService"],
            "integration_strategy": "composition_spectrum",
        },
        "risks": [],
        "open_questions": [],
        "metadata": {},
    }


async def _prepare_approved_project(session, blueprint_doc: dict[str, Any]):
    project = await create_project(
        session, owner_id="usr_test", name="Repair & Review Project", target_license="MIT"
    )
    version, _, _ = await create_version(session, project, document=blueprint_doc, created_by="test")
    approval = await request_approval(
        session,
        project,
        approval_type=ApprovedStage.BLUEPRINT,
        blueprint_version_id=version.id,
        payload={"version": version.version},
    )
    await decide(session, approval.id, user_id="usr_test", decision="granted")
    if project.status == ProjectStatus.AWAITING_APPROVAL.value:
        await transition_project(session, project, ProjectStatus.APPROVED, reason="approved")
    await session.commit()
    return project


async def test_multi_attempt_repair_loop_converges_and_reviewer_runs(session, settings_env, monkeypatch) -> None:
    monkeypatch.setattr(settings_env, "build_max_repair_attempts", 2)
    monkeypatch.setattr(settings_env, "build_stage_max_attempts", 1)

    project = await _prepare_approved_project(session, _four_strategy_blueprint())
    build = await start_build(session, project)
    await session.commit()

    sandbox = _FlakyValidationSandbox(require_marker=True)
    llm = _SelfHealingRepairLLM()
    finished = await run_build(session, build.id, sandbox=sandbox, llm=llm)

    assert finished.status == BuildStatus.COMPLETED.value
    assert finished.repair_attempts == 2
    assert llm.repair_calls == 2
    assert (finished.metrics or {}).get("review_verdict") == "pass"
    assert (finished.metrics or {}).get("attribution_complete") is True
    assert (finished.metrics or {}).get("architecture_conformant") is True

    # Verify AgentTasks recorded for both IntegratorAgent and ReviewerAgent
    tasks = list(
        (
            await session.execute(
                select(AgentTask).where(AgentTask.build_id == finished.id)
            )
        ).scalars().all()
    )
    agent_types = [task.agent_type for task in tasks]
    assert AgentType.INTEGRATOR.value in agent_types
    assert AgentType.REVIEWER.value in agent_types

    # Verify review-report and build-manifest artifacts exist and record all 4 strategies
    artifacts = list(
        (
            await session.execute(
                select(Artifact).where(Artifact.build_id == finished.id)
            )
        ).scalars().all()
    )
    kinds = {artifact.kind for artifact in artifacts}
    assert "review-report" in kinds
    assert "build-manifest" in kinds
    assert "repair-attempt" in kinds

    manifest_artifact = next(a for a in artifacts if a.kind == "build-manifest")
    manifest = json.loads((await read_artifact(manifest_artifact)).decode("utf-8"))
    assert manifest["module_composition"] == {
        "authentication": "extract",
        "cache": "package",
        "messaging": "adapt_pattern",
        "analytics": "generate",
    }
    assert manifest["composition"]["composition_strategies"] == {
        "extract": 1,
        "package": 1,
        "adapt_pattern": 1,
        "generate": 1,
    }


async def test_repair_loop_exhaustion_fails_build_honestly(session, settings_env, monkeypatch) -> None:
    monkeypatch.setattr(settings_env, "build_max_repair_attempts", 2)
    monkeypatch.setattr(settings_env, "build_stage_max_attempts", 1)

    project = await _prepare_approved_project(session, _four_strategy_blueprint())
    build = await start_build(session, project)
    await session.commit()

    sandbox = _FlakyValidationSandbox(fail_forever=True)
    finished = await run_build(session, build.id, sandbox=sandbox, llm=FakeLLMProvider())

    assert finished.status == BuildStatus.FAILED.value
    assert finished.repair_attempts == 2
    assert "validation failed" in (finished.failure_summary or "")

    # Now retry from the failed stage (unit_validation) with a healthy sandbox:
    # earlier completed stages must NOT re-run, and the build must self-recover and finish.
    prior_extract_ts = (finished.stages or {})["source_extraction"]["completed_at"]
    recovered = await run_build(
        session,
        finished.id,
        sandbox=FakeSandbox(),
        llm=FakeLLMProvider(),
        resume_from_stage="unit_validation",
    )
    assert recovered.status == BuildStatus.COMPLETED.value
    assert recovered.repair_attempts == 0
    assert (recovered.stages or {})["source_extraction"]["completed_at"] == prior_extract_ts
    assert (recovered.stages or {})["unit_validation"]["status"] == BuildStatus.COMPLETED.value
    assert (recovered.stages or {})["artifact_packaging"]["status"] == BuildStatus.COMPLETED.value
    assert (recovered.metrics or {}).get("review_verdict") == "pass"
