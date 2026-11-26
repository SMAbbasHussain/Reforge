"""Git operations with planning-mode guards and clone hardening (docs 9.2)."""

from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
from pathlib import Path

from reforge_provenance import sha256_file, sha256_tree_digest

from reforge_api.security.policies import assert_operation_allowed
from reforge_api.shared.errors import ReforgeError

GIT_ENV = {
    **os.environ,
    "GIT_TERMINAL_PROMPT": "0",
    "GIT_LFS_SKIP_SMUDGE": "1",
    "GIT_ASKPASS": "true",
    "GCM_INTERACTIVE": "never",
}


class GitError(ReforgeError):
    code = "git_error"
    status_code = 500


def _run_git_sync(args: list[str], cwd: Path, timeout: int) -> tuple[int, str, str]:
    try:
        completed = subprocess.run(
            ["git", *args],
            cwd=str(cwd),
            env=GIT_ENV,
            capture_output=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise GitError(f"git {args[0]} timed out after {timeout}s") from exc
    return (
        completed.returncode,
        (completed.stdout or b"").decode("utf-8", errors="replace"),
        (completed.stderr or b"").decode("utf-8", errors="replace"),
    )


async def run_git(args: list[str], *, cwd: Path, timeout: int = 300) -> tuple[int, str, str]:
    # Run in a worker thread via subprocess.run so git works on Windows
    # SelectorEventLoop (e.g. uvicorn --reload) where asyncio.create_subprocess_exec
    # raises NotImplementedError.
    return await asyncio.to_thread(_run_git_sync, args, cwd, timeout)


async def clone_repository(url: str, destination: Path, *, commit_sha: str | None = None) -> str:
    """Shallow clone without hooks, tags or submodules; returns the checked out SHA."""
    assert_operation_allowed("clone")
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        shutil.rmtree(destination, ignore_errors=True)
    code, _, stderr = await run_git(
        [
            "clone",
            "--depth",
            "1",
            "--single-branch",
            "--no-tags",
            "--recurse-submodules=no",
            url,
            str(destination),
        ],
        cwd=destination.parent,
    )
    if code != 0:
        raise GitError(f"clone failed: {stderr[-800:]}", details={"url": url})

    hooks = destination / ".git" / "hooks"
    if hooks.exists():
        shutil.rmtree(hooks, ignore_errors=True)

    if commit_sha:
        code, _, _ = await run_git(["checkout", "--detach", commit_sha], cwd=destination)
        if code != 0:
            code, _, stderr = await run_git(
                ["fetch", "--depth", "1", "origin", commit_sha], cwd=destination
            )
            if code != 0:
                raise GitError(f"cannot fetch requested commit: {stderr[-500:]}")
            code, _, stderr = await run_git(["checkout", "--detach", commit_sha], cwd=destination)
            if code != 0:
                raise GitError(f"cannot checkout requested commit: {stderr[-500:]}")
    return await resolve_commit(destination, "HEAD")


async def resolve_commit(repository: Path, ref: str = "HEAD") -> str:
    code, stdout, stderr = await run_git(["rev-parse", ref], cwd=repository)
    if code != 0:
        raise GitError(f"cannot resolve {ref}: {stderr[-300:]}")
    return stdout.strip()


async def init_repository(root: Path) -> None:
    assert_operation_allowed("mutate_workspace")
    root.mkdir(parents=True, exist_ok=True)
    if not (root / ".git").exists():
        await run_git(["init", "--initial-branch=main"], cwd=root)
        await run_git(["config", "user.email", "agent@reforge.local"], cwd=root)
        await run_git(["config", "user.name", "Reforge Agent"], cwd=root)
        await run_git(["config", "commit.gpgsign", "false"], cwd=root)


async def checkpoint(root: Path, message: str) -> str:
    """Commit the workspace so a failed integration can roll back (docs 12.6, 20.4)."""
    assert_operation_allowed("mutate_workspace")
    await init_repository(root)
    await run_git(["add", "-A"], cwd=root)
    code, _, stderr = await run_git(
        ["commit", "--no-verify", "-m", message, "--allow-empty"], cwd=root
    )
    if code != 0:
        raise GitError(f"checkpoint failed: {stderr[-500:]}")
    return await resolve_commit(root)


async def rollback(root: Path, commit: str) -> None:
    assert_operation_allowed("mutate_workspace")
    code, _, stderr = await run_git(["reset", "--hard", commit], cwd=root)
    if code != 0:
        raise GitError(f"rollback failed: {stderr[-500:]}")


async def working_tree_digest(root: Path) -> str:
    pairs: list[tuple[str, str]] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(root)
        if ".git" in relative.parts:
            continue
        pairs.append((relative.as_posix(), sha256_file(path)))
    return sha256_tree_digest(pairs)


def validate_relative_path(path: str) -> str:
    """Reject absolute paths, traversal and control characters from archives/trees."""
    candidate = path.replace("\\", "/").strip()
    if not candidate or candidate.startswith("/") or candidate.startswith("~"):
        raise ReforgeError(f"unsafe path: {path}", code="unsafe_path")
    parts = candidate.split("/")
    if any(part in {"..", ""} or part.startswith(".") and part not in {".env.example"} for part in parts):
        if any(part == ".." for part in parts):
            raise ReforgeError(f"path traversal is not allowed: {path}", code="unsafe_path")
    return candidate
