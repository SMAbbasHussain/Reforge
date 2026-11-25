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


@dataclass
class SandboxPolicy:
    """Resource and command policy for untrusted execution (docs 16.2)."""

    image: str = "reforge-sandbox:latest"
    cpus: str = "2"
    memory_mb: int = 2048
    pids_limit: int = 256
    timeout_seconds: int = 900
    network: str = "none"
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

    def validate_command(self, argv: list[str]) -> None:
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

    def docker_args(self, workspace_path: str) -> list[str]:
        """Hardened `docker run` arguments: no socket, no root, capped resources."""
        return [
            "run",
            "--rm",
            "--network",
            self.network,
            "--cpus",
            self.cpus,
            "--memory",
            f"{self.memory_mb}m",
            "--pids-limit",
            str(self.pids_limit),
            "--user",
            "1000:1000",
            "--read-only",
            "--tmpfs",
            "/tmp:rw,size=256m",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges",
            "--mount",
            f"type=bind,source={workspace_path},target={self.workspace_mount}",
            "--workdir",
            self.workspace_mount,
            self.image,
        ]
