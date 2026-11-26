"""Compiler-native TypeScript dependency closure (ADR 0006).

`ts_closure.mjs` performs symbol-level module resolution with the TypeScript
compiler API. This module invokes it for a repository on disk or for in-memory
snapshot text, and reports when the compiler is unavailable so the caller can
fall back to the lexical resolver instead of silently pretending resolution
succeeded.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger(__name__)

SCRIPT_PATH = Path(__file__).with_name("ts_closure.mjs")


@dataclass
class TypeScriptClosure:
    files: list[str] = field(default_factory=list)
    external_packages: list[str] = field(default_factory=list)
    entry_points: list[str] = field(default_factory=list)
    declarations: list[str] = field(default_factory=list)
    type_only_imports: list[str] = field(default_factory=list)
    unresolved: list[str] = field(default_factory=list)
    engine: str = "typescript"
    version: str = ""
    tsconfig: str | None = None
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.error is None and bool(self.files)


def node_available() -> bool:
    return shutil.which("node") is not None


def analyze_typescript_closure(
    repo_root: Path | str,
    entry_points: list[str] | None = None,
    *,
    tsconfig: str | None = None,
    timeout: int = 90,
    typescript_path: str | None = None,
) -> TypeScriptClosure:
    """Run the compiler-API closure analyzer for a repository path."""
    root = Path(repo_root).resolve()
    if not node_available():
        return TypeScriptClosure(error="node is not installed")
    if not SCRIPT_PATH.exists():
        return TypeScriptClosure(error=f"analyzer script missing: {SCRIPT_PATH}")
    entries = ",".join(entry for entry in (entry_points or []) if entry)
    command = ["node", str(SCRIPT_PATH), str(root), entries]
    if tsconfig:
        command.append(tsconfig)
    environment = dict(os.environ)
    if typescript_path:
        environment["TS_ANALYZER_TYPESCRIPT"] = typescript_path
    else:
        # Reuse the control plane's own TypeScript install (hoisted workspace
        # dependency) even when the analysed snapshot lives in a temp dir.
        for base in (Path.cwd(), root, *Path.cwd().parents):
            candidate = base / "node_modules" / "typescript"
            if candidate.exists():
                environment["TS_ANALYZER_TYPESCRIPT"] = str(candidate)
                break
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout,
            env=environment,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return TypeScriptClosure(error=str(exc))
    if completed.returncode != 0:
        return TypeScriptClosure(
            error=(completed.stderr or completed.stdout or "typescript analyzer failed")[-2000:]
        )
    try:
        payload = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        return TypeScriptClosure(error=f"invalid analyzer output: {exc}")
    return TypeScriptClosure(
        files=list(payload.get("files") or []),
        external_packages=list(payload.get("externalPackages") or []),
        entry_points=list(payload.get("entryPoints") or []),
        declarations=list(payload.get("declarations") or []),
        type_only_imports=list(payload.get("typeOnlyImports") or []),
        unresolved=list(payload.get("unresolved") or []),
        version=str(payload.get("version") or ""),
        tsconfig=payload.get("tsconfig"),
    )


def analyze_typescript_texts(
    texts: dict[str, str],
    entry_points: list[str],
    *,
    timeout: int = 90,
) -> TypeScriptClosure:
    """Materialise snapshot text in a temporary directory and analyse it.

    The directory contains the snapshot's own package.json/tsconfig.json, so path
    aliases and package exports resolve exactly as they would in a clone. It is
    removed afterwards; nothing from it enters the build archive.
    """
    with tempfile.TemporaryDirectory(prefix="reforge-ts-") as directory:
        root = Path(directory)
        for relative, text in texts.items():
            safe = Path(relative)
            if safe.is_absolute() or ".." in safe.parts:
                continue
            target = root / safe
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
        return analyze_typescript_closure(root, entry_points, timeout=timeout)
