"""Build the minimal source closure for a module (docs 11.2-11.4).

Imports are traced from the entry points inward. The result distinguishes
internal source dependencies from external packages so a whole repository is
never pulled in because of one import.
"""

from __future__ import annotations

import posixpath
import re
from collections import deque
from dataclasses import dataclass, field
from typing import Any

from reforge_provenance import LicenseStatus, license_status

from reforge_api.intelligence.indexing import extract_symbols, language_for

SUPPORTED_LANGUAGES = {"typescript", "javascript"}
RESOLUTION_SUFFIXES = (
    "",
    ".ts",
    ".tsx",
    ".js",
    ".jsx",
    ".mjs",
    ".cjs",
    "/index.ts",
    "/index.tsx",
    "/index.js",
    "/index.mjs",
    ".py",
    "/__init__.py",
)

NODE_BUILTINS = {
    "fs",
    "path",
    "os",
    "http",
    "https",
    "crypto",
    "stream",
    "util",
    "events",
    "url",
    "buffer",
    "zlib",
    "child_process",
    "net",
    "tls",
}

LICENSE_FILE_NAMES = {"license", "license.md", "license.txt", "copying", "notice", "notice.md"}


@dataclass
class ExtractionPlan:
    module_id: str
    entry_points: list[str] = field(default_factory=list)
    files: list[str] = field(default_factory=list)
    external_packages: list[str] = field(default_factory=list)
    env_vars: list[str] = field(default_factory=list)
    license_files: list[str] = field(default_factory=list)
    strategy: str = "module"
    requires_approval: bool = False
    license_spdx: str | None = None
    deferred: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "module_id": self.module_id,
            "entry_points": self.entry_points,
            "files": self.files,
            "external_packages": self.external_packages,
            "env_vars": self.env_vars,
            "license_files": self.license_files,
            "strategy": self.strategy,
            "requires_approval": self.requires_approval,
            "license_spdx": self.license_spdx,
            "deferred": self.deferred,
            "notes": self.notes,
        }


def resolve_import(specifier: str, from_path: str, known: dict[str, str]) -> str | None:
    """Resolve a relative (or absolute internal) import to a known file path."""
    if specifier.startswith("."):
        base = posixpath.normpath(posixpath.join(posixpath.dirname(from_path), specifier))
    else:
        base = specifier.replace(".", "/")
    candidates = [base]
    stem, extension = posixpath.splitext(base)
    if extension in {".js", ".jsx", ".mjs", ".cjs"}:
        # TypeScript sources are often imported with their emitted .js specifier.
        candidates.extend(f"{stem}{alt}" for alt in (".ts", ".tsx", ".mts", ".js", ".mjs", ".cjs"))
        candidates.extend(f"{stem}/index{alt}" for alt in (".ts", ".tsx", ".js"))
    candidates.extend(f"{base}{suffix}" for suffix in RESOLUTION_SUFFIXES)
    for candidate in candidates:
        if candidate in known:
            return candidate
    return None


def _package_name(specifier: str) -> str | None:
    if specifier.startswith("node:") or specifier in NODE_BUILTINS:
        return None
    if specifier.startswith((".", "/", "@/")):
        return None
    parts = specifier.split("/")
    if specifier.startswith("@"):
        return "/".join(parts[:2]) if len(parts) >= 2 else specifier
    return parts[0]


def _strategy_for(count: int) -> str:
    if count <= 5:
        return "symbol"
    if count <= 40:
        return "module"
    if count <= 200:
        return "directory"
    return "repository"


def plan_extraction(
    *,
    module_id: str,
    texts: dict[str, str],
    entry_points: list[str],
    license_spdx: str | None,
    max_files: int = 200,
) -> ExtractionPlan:
    plan = ExtractionPlan(module_id=module_id, license_spdx=license_spdx)
    known = {path: language for path in texts if (language := language_for(path)) != "unknown"}

    plan.license_files = sorted(
        path for path in texts if posixpath.basename(path).lower() in LICENSE_FILE_NAMES
    )

    seeds = [entry for entry in entry_points if entry in known]
    if not seeds:
        seeds = [
            path
            for path in sorted(known, key=lambda item: len(texts[item]))
            if language_for(path) in SUPPORTED_LANGUAGES
        ][:5]
        plan.notes.append("no entry point matched; seeded from smallest supported files")

    supported = [seed for seed in seeds if language_for(seed) in SUPPORTED_LANGUAGES]
    plan.deferred = sorted(set(seeds) - set(supported))
    if not supported:
        plan.notes.append("no supported source files for the target ecosystem")
        plan.requires_approval = license_status(license_spdx) is not LicenseStatus.ALLOWED
        return plan

    closure: set[str] = set()
    queue: deque[str] = deque(supported)
    externals: set[str] = set()
    env_vars: set[str] = set()

    while queue:
        path = queue.popleft()
        if path in closure:
            continue
        if language_for(path) not in SUPPORTED_LANGUAGES:
            plan.deferred.append(path)
            continue
        closure.add(path)
        if len(closure) > max_files:
            plan.notes.append(f"closure truncated at {max_files} files")
            break
        text = texts.get(path, "")
        parsed = extract_symbols(path, text, language_for(path))
        for specifier in parsed.imports:
            resolved = resolve_import(specifier, path, known)
            if resolved is not None:
                if resolved not in closure:
                    queue.append(resolved)
                continue
            package = _package_name(specifier)
            if package:
                externals.add(package)
        for match in re.finditer(r"process\.env\.([A-Z0-9_]+)", text):
            env_vars.add(match.group(1))
        for match in re.finditer(r"os\.environ(?:\.get)?\(\s*['\"]([A-Z0-9_]+)['\"]", text):
            env_vars.add(match.group(1))

    plan.entry_points = supported
    plan.files = sorted(closure)
    plan.external_packages = sorted(externals)
    plan.env_vars = sorted(env_vars)
    plan.strategy = _strategy_for(len(plan.files))
    plan.requires_approval = license_status(license_spdx) is not LicenseStatus.ALLOWED
    if plan.requires_approval:
        plan.notes.append("license is unclear or restricts reuse; approval required")
    return plan
