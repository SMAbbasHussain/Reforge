"""Validation runner: static, unit, integration and security checks (docs 13.2).

Every command executes inside the sandbox. Failures are classified so the
orchestrator can decide between a bounded repair attempt and a build failure.
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path

from reforge_api.execution.package_managers import detect_commands
from reforge_api.execution.sandbox import SandboxManager, SandboxResult
from reforge_api.security.policies import SandboxPhase

SECRET_PATTERNS = [
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"sk-[A-Za-z0-9]{24,}"),
    re.compile(r"(?i)-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----"),
]


@dataclass
class CheckResult:
    name: str
    category: str
    passed: bool
    output: str = ""
    exit_code: int = 0
    phase: str = ""
    network: str = ""
    read_only: bool = False
    ignore_scripts: bool = False
    command: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, object]:
        return {
            "name": self.name,
            "category": self.category,
            "passed": self.passed,
            "exit_code": self.exit_code,
            "command": self.command,
            "phase": self.phase,
            "network": self.network,
            "read_only": self.read_only,
            "ignore_scripts": self.ignore_scripts,
            "output": self.output[-4000:],
        }


@dataclass
class ValidationReport:
    checks: list[CheckResult] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return all(check.passed for check in self.checks)

    @property
    def failures(self) -> list[CheckResult]:
        return [check for check in self.checks if not check.passed]

    def by_category(self, category: str) -> bool:
        relevant = [check for check in self.checks if check.category == category]
        return bool(relevant) and all(check.passed for check in relevant)

    def as_dict(self) -> dict[str, object]:
        return {
            "passed": self.passed,
            "checks": [check.as_dict() for check in self.checks],
        }


def classify_failure(result: SandboxResult) -> str:
    output = f"{result.stdout}\n{result.stderr}".lower()
    if result.timed_out:
        return "timeout"
    if "cannot find module" in output or "module not found" in output:
        return "missing_dependency"
    if "error ts" in output or "syntaxerror" in output:
        return "type_error"
    if "assertionerror" in output or "failing tests" in output:
        return "test_failure"
    if "eaddrinuse" in output:
        return "port_conflict"
    if "permission denied" in output:
        return "permission"
    return "unknown"


def scan_for_secrets(root: Path) -> list[str]:
    findings: list[str] = []
    for path in root.rglob("*"):
        if not path.is_file() or {".git", "node_modules"} & set(path.parts):
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for pattern in SECRET_PATTERNS:
            if pattern.search(text):
                findings.append(path.relative_to(root).as_posix())
    return sorted(set(findings))


def redact_secrets(root: Path) -> list[str]:
    """Redact hardcoded secret literals (often example URLs/keys in upstream repos) in-place."""
    redacted_files: list[str] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or {".git", "node_modules"} & set(path.parts):
            continue
        try:
            original = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        updated = original
        for pattern in SECRET_PATTERNS:
            updated = pattern.sub("REDACTED_SECRET", updated)
        if updated != original:
            path.write_text(updated, encoding="utf-8")
            redacted_files.append(path.relative_to(root).as_posix())
    return redacted_files


async def run_sandbox_check(
    sandbox: SandboxManager,
    *,
    name: str,
    category: str,
    argv: list[str],
    workspace: Path,
    timeout: int | None = None,
    phase: str = SandboxPhase.BUILD_AND_TEST,
) -> CheckResult:
    result = await sandbox.run(argv, workspace=workspace, timeout=timeout, phase=phase)
    output = f"{result.stdout}\n{result.stderr}".strip()
    return CheckResult(
        name=name,
        category=category,
        passed=result.ok,
        output=output,
        exit_code=result.exit_code,
        phase=result.phase,
        network=result.network,
        read_only=result.read_only,
        ignore_scripts=result.ignore_scripts,
        command=result.command,
    )


ProgressInfo = dict[str, str | int | bool | None]
ProgressCallback = Callable[[ProgressInfo], Awaitable[None]]


def _tail(text: str, limit: int = 2000) -> str:
    cleaned = (text or "").strip()
    return cleaned[-limit:] if len(cleaned) > limit else cleaned


async def run_validation(
    sandbox: SandboxManager,
    workspace: Path,
    *,
    categories: tuple[str, ...] = ("static", "build", "unit", "integration", "security"),
    progress: ProgressCallback | None = None,
) -> ValidationReport:
    """Run the requested validation categories inside the sandbox.

    ``progress`` receives one event per check as it starts and finishes so the
    orchestrator can stream live per-check status to the UI.
    """
    report = ValidationReport()
    commands = detect_commands(workspace)

    async def track(name: str, category: str, run: Callable[[], Awaitable[CheckResult]]) -> None:
        if progress is not None:
            await progress({"check": name, "category": category, "status": "started"})
        result = await run()
        if progress is not None:
            await progress(
                {
                    "check": name,
                    "category": category,
                    "status": "passed" if result.passed else "failed",
                    "exit_code": result.exit_code,
                    "output": _tail(result.output),
                }
            )
        report.checks.append(result)

    if "static" in categories:
        if not commands.install:
            pass
        else:
            for argv in commands.install[:1]:
                await track(
                    "install",
                    "static",
                    lambda argv=argv: run_sandbox_check(
                        sandbox,
                        name="install",
                        category="static",
                        argv=argv,
                        workspace=workspace,
                        phase=SandboxPhase.DEPENDENCY_FETCH,
                    ),
                )
        for argv in commands.typecheck[:1]:
            await track(
                "typecheck",
                "static",
                lambda argv=argv: run_sandbox_check(
                    sandbox, name="typecheck", category="static", argv=argv, workspace=workspace
                ),
            )

    if "build" in categories:
        for argv in commands.build[:1]:
            await track(
                "build",
                "build",
                lambda argv=argv: run_sandbox_check(
                    sandbox, name="build", category="build", argv=argv, workspace=workspace
                ),
            )

    if "unit" in categories and commands.test:
        for argv in commands.test[:1]:
            await track(
                "tests",
                "integration",
                lambda argv=argv: run_sandbox_check(
                    sandbox, name="tests", category="integration", argv=argv, workspace=workspace
                ),
            )

    if "security" in categories:
        if progress is not None:
            await progress({"check": "secret-scan", "category": "security", "status": "started"})
        findings = scan_for_secrets(workspace)
        result = CheckResult(
            name="secret-scan",
            category="security",
            passed=not findings,
            output=", ".join(findings),
        )
        if progress is not None:
            await progress(
                {
                    "check": "secret-scan",
                    "category": "security",
                    "status": "passed" if result.passed else "failed",
                    "output": _tail(result.output),
                }
            )
        report.checks.append(result)
    return report
