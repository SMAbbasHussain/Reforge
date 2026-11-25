"""Phase 2 gate: planning mode cannot clone, install or write source."""

from __future__ import annotations

import pytest
from reforge_api.execution.git_ops import clone_repository, init_repository
from reforge_api.extraction.closure import plan_extraction
from reforge_api.extraction.copy import extract_module
from reforge_api.security.policies import (
    SandboxPolicy,
    assert_operation_allowed,
    build_mode,
    planning_mode,
)
from reforge_api.shared.errors import PlanningModeViolation

TEXTS = {"src/index.ts": "export const value = 1;\n"}


async def test_clone_is_blocked_in_planning_mode(tmp_path):
    with planning_mode():
        with pytest.raises(PlanningModeViolation):
            await clone_repository("https://example.invalid/repo.git", tmp_path / "repo")


async def test_workspace_write_is_blocked_in_planning_mode(tmp_path):
    plan = plan_extraction(
        module_id="core", texts=TEXTS, entry_points=["src/index.ts"], license_spdx="MIT"
    )
    with planning_mode():
        with pytest.raises(PlanningModeViolation):
            await init_repository(tmp_path / "workspace")
    with planning_mode():
        with pytest.raises(PlanningModeViolation):
            extract_module(
                plan=plan,
                texts=TEXTS,
                destination_root=tmp_path,
                repository="fixtures/core",
                commit_sha="0" * 40,
                license_spdx="MIT",
            )


async def test_build_mode_allows_workspace_initialisation(tmp_path):
    with build_mode():
        await init_repository(tmp_path / "workspace")
    assert (tmp_path / "workspace" / ".git").exists()


def test_sandbox_command_allowlist_and_denylist():
    policy = SandboxPolicy()
    policy.validate_command(["npm", "run", "build"])
    with pytest.raises(PlanningModeViolation):
        policy.validate_command(["curl", "http://attacker.invalid"])
    with pytest.raises(PlanningModeViolation):
        policy.validate_command(["cat", "/var/run/docker.sock"])
    arguments = policy.docker_args("/tmp/workspace")
    assert "--network" in arguments
    assert arguments[arguments.index("--network") + 1] == "none"
    assert "--cap-drop" in arguments
    assert "/var/run/docker.sock" not in " ".join(arguments)


def test_assert_operation_allowed_is_a_noop_in_build_mode():
    with build_mode():
        assert_operation_allowed("clone")
        assert_operation_allowed("docker_run")
