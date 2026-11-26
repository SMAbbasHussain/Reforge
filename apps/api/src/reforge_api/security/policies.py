"""Policy enforcement in code, not prompts (docs 6.5, 14.1, 16.2, 16.4).

Planning mode must not clone repositories, install packages, execute commands or
mutate a workspace. Execution helpers call :func:`assert_operation_allowed`, and
the planning workflow runs inside :func:`planning_mode`, so a violation fails
closed even if an agent asks for it.
"""

from __future__ import annotations

import contextvars
import re
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from enum import StrEnum

from reforge_api.shared.errors import PlanningModeViolation

PLANNING_FORBIDDEN_OPERATIONS: frozenset[str] = frozenset(
    {
        "clone",
        "fetch",
        "install",
        "execute",
        "build",
        "test",
        "docker_run",
        "write_source",
        "mutate_workspace",
        "delete_workspace",
    }
)

_mode: contextvars.ContextVar[str] = contextvars.ContextVar("reforge_execution_mode", default="build")


def set_mode(mode: str) -> None:
    if mode not in {"planning", "build"}:
        raise ValueError(f"unknown mode: {mode}")
    _mode.set(mode)


def current_mode() -> str:
    return _mode.get()


@contextmanager
def planning_mode() -> Iterator[None]:
    token = _mode.set("planning")
    try:
        yield
    finally:
        _mode.reset(token)


@contextmanager
def build_mode() -> Iterator[None]:
    token = _mode.set("build")
    try:
        yield
    finally:
        _mode.reset(token)


def assert_operation_allowed(operation: str) -> None:
    if _mode.get() == "planning" and operation in PLANNING_FORBIDDEN_OPERATIONS:
        raise PlanningModeViolation(
            f"operation '{operation}' is not permitted in Planning Mode",
            details={"operation": operation, "mode": "planning"},
        )


class SandboxPhase(StrEnum):
    """Two-phase execution (ADR 0007): fetch first, then run air-gapped."""

    DEPENDENCY_FETCH = "dependency_fetch"
    BUILD_AND_TEST = "build_and_test"


@dataclass
class SandboxPolicy:
    """Resource and command policy for untrusted execution (docs 16.2)."""

    image: str = "reforge-sandbox:latest"
    cpus: str = "2"
    memory_mb: int = 2048
    pids_limit: int = 256
    timeout_seconds: int = 900
    dependency_fetch_timeout_seconds: int = 600
    # Build/test phase is always `none`; fetch uses an allowlisted proxy network.
    network: str = "none"
    egress_network: str = "reforge-egress"
    egress_proxy: str = "http://egress-proxy:3128"
    workspace_mount: str = "/workspace"
    allowed_commands: tuple[str, ...] = (
        "npm",
        "npx",
        "node",
        "pnpm",
        "yarn",
        "python",
        "python3",
        "pip",
        "uv",
        "pytest",
        "ruff",
        "mypy",
        "npx tsc",
        "git",
        "sh",
        "bash",
        "cat",
        "ls",
    )
    denied_patterns: tuple[str, ...] = (
        r"\.\./\.\.",
        r"/etc/shadow",
        r"/var/run/docker\.sock",
        r"curl\s+http://169\.254\.169\.254",
        r"nc\s+-e",
        r"rm\s+-rf\s+/(?!workspace)",
    )
    extra: dict[str, str] = field(default_factory=dict)

    def validate_command(self, argv: list[str], *, phase: str = SandboxPhase.BUILD_AND_TEST) -> None:
        if not argv:
            raise PlanningModeViolation("empty command")
        executable = argv[0].split("/")[-1]
        allowed = {command.split()[0] for command in self.allowed_commands}
        if executable not in allowed:
            raise PlanningModeViolation(
                f"command '{executable}' is not on the sandbox allowlist",
                details={"command": executable},
            )
        joined = " ".join(argv)
        for pattern in self.denied_patterns:
            if re.search(pattern, joined):
                raise PlanningModeViolation(
                    "command matches a denied sandbox pattern",
                    details={"pattern": pattern},
                )
        if str(phase) == SandboxPhase.DEPENDENCY_FETCH.value:
            self.assert_dependency_fetch_command(argv, executable)

    def assert_dependency_fetch_command(self, argv: list[str], executable: str | None = None) -> None:
        """Only package installation is allowed in the fetch phase."""
        command = executable or argv[0].split("/")[-1]
        if command not in {"npm", "pnpm", "yarn", "uv", "pip", "pip3"}:
            raise PlanningModeViolation(
                "the dependency-fetch phase may only run a package manager",
                details={"command": command},
            )
        install_tokens = {"install", "ci", "add", "i", "sync"}
        if not any(token in argv for token in install_tokens):
            raise PlanningModeViolation(
                "the dependency-fetch phase may only install dependencies",
                details={"command": " ".join(argv)},
            )
        if command in {"npm", "pnpm", "yarn"} and "--ignore-scripts" not in argv:
            raise PlanningModeViolation(
                "dependency installation must disable lifecycle scripts with --ignore-scripts",
                details={"command": " ".join(argv)},
            )

    def docker_args(
        self, workspace_path: str, *, phase: str = SandboxPhase.BUILD_AND_TEST
    ) -> list[str]:
        """Hardened `docker run` arguments, parameterised by execution phase."""
        fetch = str(phase) == SandboxPhase.DEPENDENCY_FETCH.value
        arguments = [
            "run",
            "--rm",
            "--network",
            self.egress_network if fetch else self.network,
            "--cpus",
            self.cpus,
            "--memory",
            f"{self.memory_mb}m",
            "--pids-limit",
            str(self.pids_limit),
            "--ulimit",
            "nofile=1024:1024",
            "--user",
            "1000:1000",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges",
            "--mount",
            f"type=bind,source={workspace_path},target={self.workspace_mount}",
            "--workdir",
            self.workspace_mount,
        ]
        if fetch:
            # The fetch phase writes node_modules, so only the rootfs remains
            # read-only; lifecycle scripts are disabled by the command policy.
            arguments.extend(["--tmpfs", "/tmp:rw,size=256m"])
            arguments.extend(["--env", "NPM_CONFIG_IGNORE_SCRIPTS=true"])
            arguments.extend(["--env", "npm_config_ignore_scripts=true"])
            # The egress network is internal and has one route: this proxy.
            # The proxy allows only the npm registry and returns 403 otherwise.
            for key in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
                arguments.extend(["--env", f"{key}={self.egress_proxy}"])
            arguments.extend(["--env", "NO_PROXY=localhost,127.0.0.1"])
            arguments.extend(["--env", f"npm_config_proxy={self.egress_proxy}"])
            arguments.extend(["--env", f"npm_config_https_proxy={self.egress_proxy}"])
        else:
            arguments.extend(["--read-only", "--tmpfs", "/tmp:rw,size=256m"])
            arguments.extend(["--tmpfs", "/root:rw,size=64m"])
        arguments.append(self.image)
        return arguments

    def timeout_for(self, phase: str = SandboxPhase.BUILD_AND_TEST) -> int:
        if str(phase) == SandboxPhase.DEPENDENCY_FETCH.value:
            return self.dependency_fetch_timeout_seconds
        return self.timeout_seconds
