"""Two-phase sandbox gate (ADR 0007)."""

from __future__ import annotations

import pytest
from reforge_api.execution.sandbox import FakeSandbox
from reforge_api.execution.test_runner import run_validation
from reforge_api.security.policies import (
    SandboxPhase,
    SandboxPolicy,
    assert_operation_allowed,
)
from reforge_api.shared.errors import PlanningModeViolation


def test_dependency_fetch_uses_egress_network_and_disables_scripts():
    policy = SandboxPolicy()
    arguments = policy.docker_args("/tmp/workspace", phase=SandboxPhase.DEPENDENCY_FETCH)
    assert arguments[arguments.index("--network") + 1] == "reforge-egress"
    assert "--read-only" not in arguments
    assert "NPM_CONFIG_IGNORE_SCRIPTS=true" in arguments
    assert "--cap-drop" in arguments
    assert "--user" in arguments


def test_build_phase_is_air_gapped_and_read_only():
    policy = SandboxPolicy()
    arguments = policy.docker_args("/tmp/workspace", phase=SandboxPhase.BUILD_AND_TEST)
    assert arguments[arguments.index("--network") + 1] == "none"
    assert "--read-only" in arguments
    assert "--ulimit" in arguments
    assert "/var/run/docker.sock" not in " ".join(arguments)


def test_install_commands_must_disable_lifecycle_scripts():
    policy = SandboxPolicy()
    policy.validate_command(
        ["npm", "install", "--ignore-scripts"], phase=SandboxPhase.DEPENDENCY_FETCH
    )
    with pytest.raises(PlanningModeViolation):
        policy.validate_command(["npm", "install"], phase=SandboxPhase.DEPENDENCY_FETCH)
    with pytest.raises(PlanningModeViolation):
        policy.validate_command(["node", "dist/index.js"], phase=SandboxPhase.DEPENDENCY_FETCH)
    with pytest.raises(PlanningModeViolation):
        policy.validate_command(["npm", "run", "build"], phase=SandboxPhase.DEPENDENCY_FETCH)


def test_validation_runs_install_then_build_in_separate_phases(tmp_path):
    (tmp_path / "package.json").write_text(
        '{"scripts": {"typecheck": "tsc", "build": "tsc"}, "dependencies": {}}',
        encoding="utf-8",
    )
    sandbox = FakeSandbox()
    report = __import__("asyncio").run(
        run_validation(sandbox, tmp_path, categories=("static", "build"))
    )
    assert report.passed
    assert sandbox.phases[0] == SandboxPhase.DEPENDENCY_FETCH.value
    assert all(phase == SandboxPhase.BUILD_AND_TEST.value for phase in sandbox.phases[1:])
    assert sandbox.calls[0][0] == ["npm", "install", "--ignore-scripts"]


def test_sandbox_operation_is_blocked_in_planning_mode():
    from reforge_api.security.policies import planning_mode

    with planning_mode():
        with pytest.raises(PlanningModeViolation):
            assert_operation_allowed("docker_run")
