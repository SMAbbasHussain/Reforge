"""Sandboxed command execution (docs 13.1, 16.2).

Untrusted code never executes in the API process: the docker sandbox runs each
command in a disposable container with no network, no host socket, dropped
capabilities, a non-root user and hard resource limits. Tests use
`FakeSandbox`, which records commands without executing anything.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, runtime_checkable

from reforge_observability import get_logger, metrics

from reforge_api.security.policies import SandboxPolicy, assert_operation_allowed
from reforge_api.settings import get_settings
from reforge_api.shared.errors import SandboxUnavailable

log = get_logger(__name__)


@dataclass
class SandboxResult:
    command: list[str]
    exit_code: int = 0
    stdout: str = ""
    stderr: str = ""
    duration_ms: float = 0.0
    timed_out: bool = False

    @property
    def ok(self) -> bool:
        return self.exit_code == 0 and not self.timed_out


@runtime_checkable
class SandboxManager(Protocol):
    name: str

    async def run(
        self, argv: list[str], *, workspace: Path, timeout: int | None = None
    ) -> SandboxResult:
        ...

    async def available(self) -> bool:
        ...


class DockerSandbox:
    name = "docker"

    def __init__(self, policy: SandboxPolicy | None = None) -> None:
        settings = get_settings()
        self.policy = policy or SandboxPolicy(
            image=settings.sandbox_image,
            cpus=settings.sandbox_cpu_limit,
            memory_mb=settings.sandbox_memory_mb,
            timeout_seconds=settings.sandbox_timeout_seconds,
            network="none",
        )
        self._available: bool | None = None

    async def available(self) -> bool:
        if self._available is not None:
            return self._available
        try:
            process = await asyncio.create_subprocess_exec(
                "docker",
                "info",
                "--format",
                "{{.ServerVersion}}",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            await asyncio.wait_for(process.communicate(), timeout=10)
            self._available = process.returncode == 0
        except Exception:
            self._available = False
        return self._available

    async def run(
        self, argv: list[str], *, workspace: Path, timeout: int | None = None
    ) -> SandboxResult:
        assert_operation_allowed("docker_run")
        self.policy.validate_command(argv)
        if not await self.available():
            raise SandboxUnavailable(
                "Docker daemon is not available; start Docker Desktop to run Build Mode"
            )
        command = ["docker", *self.policy.docker_args(str(workspace.resolve())), *argv]
        limit = timeout or self.policy.timeout_seconds
        started = time.perf_counter()
        process = await asyncio.create_subprocess_exec(
            *command,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        timed_out = False
        try:
            stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=limit)
        except TimeoutError:
            timed_out = True
            process.kill()
            stdout, stderr = await process.communicate()
        duration = (time.perf_counter() - started) * 1000
        result = SandboxResult(
            command=argv,
            exit_code=process.returncode or 0,
            stdout=stdout.decode("utf-8", errors="replace")[-20000:],
            stderr=stderr.decode("utf-8", errors="replace")[-20000:],
            duration_ms=round(duration, 2),
            timed_out=timed_out,
        )
        metrics.increment(
            "sandbox.commands", outcome="ok" if result.ok else "failed", engine="docker"
        )
        metrics.observe("sandbox.command.duration_ms", result.duration_ms, engine="docker")
        log.info(
            "sandbox_command",
            command=" ".join(argv)[:300],
            exit_code=result.exit_code,
            duration_ms=result.duration_ms,
            timed_out=timed_out,
        )
        return result


class FakeSandbox:
    """Deterministic sandbox for tests and offline development.

    Nothing is executed. A handler can be supplied to simulate failures.
    """

    name = "fake"

    def __init__(
        self,
        handler: Callable[[list[str], Path], SandboxResult] | None = None,
        default: SandboxResult | None = None,
    ) -> None:
        self.handler = handler
        self.default = default or SandboxResult(command=[], exit_code=0, stdout="ok")
        self.calls: list[tuple[list[str], str]] = []
        self._results: list[tuple[str, SandboxResult]] = []

    def on(self, substring: str, result: SandboxResult) -> None:
        self._results.append((substring, result))

    async def available(self) -> bool:
        return True

    async def run(
        self, argv: list[str], *, workspace: Path, timeout: int | None = None
    ) -> SandboxResult:
        self.calls.append((list(argv), str(workspace)))
        joined = " ".join(argv)
        result: SandboxResult | None = None
        for substring, expected in self._results:
            if substring in joined:
                result = SandboxResult(
                    command=argv,
                    exit_code=expected.exit_code,
                    stdout=expected.stdout,
                    stderr=expected.stderr,
                    timed_out=expected.timed_out,
                )
                break
        if result is None and self.handler is not None:
            result = self.handler(argv, workspace)
        if result is None:
            result = SandboxResult(
                command=argv,
                exit_code=self.default.exit_code,
                stdout=self.default.stdout,
                stderr=self.default.stderr,
                duration_ms=self.default.duration_ms,
                timed_out=self.default.timed_out,
            )
        metrics.increment("sandbox.commands", outcome="ok" if result.ok else "failed", engine="fake")
        return result


_sandbox: SandboxManager | None = None


def get_sandbox() -> SandboxManager:
    global _sandbox
    if _sandbox is not None:
        return _sandbox
    settings = get_settings()
    if settings.sandbox_mode == "fake":
        _sandbox = FakeSandbox()
    else:
        _sandbox = DockerSandbox()
    return _sandbox


def set_sandbox(sandbox: SandboxManager) -> None:
    global _sandbox
    _sandbox = sandbox


def reset_sandbox() -> None:
    global _sandbox
    _sandbox = None
