"""Package manager and command detection (docs 9.3, 13.1)."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class ProjectCommands:
    package_manager: str = "npm"
    install: list[list[str]] = field(default_factory=list)
    build: list[list[str]] = field(default_factory=list)
    test: list[list[str]] = field(default_factory=list)
    typecheck: list[list[str]] = field(default_factory=list)
    runtime: str = "node"


def detect_commands(root: Path) -> ProjectCommands:
    commands = ProjectCommands()
    package_json = root / "package.json"
    if package_json.exists():
        try:
            manifest = json.loads(package_json.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            manifest = {}
        scripts = manifest.get("scripts") or {}
        if (root / "pnpm-lock.yaml").exists():
            commands.package_manager = "pnpm"
        elif (root / "yarn.lock").exists():
            commands.package_manager = "yarn"
        if (root / "node_modules").exists():
            commands.install = []
        else:
            # Phase 1 policy: lifecycle scripts never run while fetching.
            install_flag = "--ignore-scripts"
            commands.install = [[commands.package_manager, "install", install_flag]]
        if "typecheck" in scripts:
            commands.typecheck = [[commands.package_manager, "run", "typecheck"]]
        elif (root / "tsconfig.json").exists():
            commands.typecheck = [["npx", "--no-install", "tsc", "-p", "."]]
        if "build" in scripts:
            commands.build = [[commands.package_manager, "run", "build"]]
        if "test" in scripts:
            commands.test = [[commands.package_manager, "test"]]
        return commands

    if (root / "pyproject.toml").exists():
        commands.package_manager = "uv"
        commands.runtime = "python"
        commands.install = [["uv", "sync", "--no-dev"]]
        commands.test = [["pytest"]]
        commands.typecheck = [["mypy", "."]]
    return commands
