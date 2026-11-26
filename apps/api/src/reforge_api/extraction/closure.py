"""Build the minimal source closure for a module (docs 11.2-11.4, ADR 0006).

Imports are traced from the entry points inward. The result distinguishes
internal source dependencies from external package dependencies so a whole
repository is never pulled in because of one import.

The primary engine is the TypeScript compiler API (``extraction.typescript``),
which resolves tsconfig ``paths``, package.json ``exports``, barrel re-exports,
type-only imports and ambient declarations. The lexical resolver below remains
as a fast polyglot fallback and never claims to be compiler-accurate.
"""

from __future__ import annotations

import json
import posixpath
import re
from collections import deque
from dataclasses import dataclass, field
from typing import Any

from reforge_blueprint_schema import TargetChassis
from reforge_provenance import (
    LicenseStatus,
    evaluate_license_policy,
    license_status,
)

from reforge_api.compatibility.chassis import ChassisConflict, detect_chassis_conflicts
from reforge_api.extraction.typescript import TypeScriptClosure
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
    composition_strategy: str = "extract"
    resolution_engine: str = "lexical"
    requires_approval: bool = False
    license_spdx: str | None = None
    license_policy: dict[str, Any] = field(default_factory=dict)
    chassis_conflicts: list[dict[str, Any]] = field(default_factory=list)
    declarations: list[str] = field(default_factory=list)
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
            "composition_strategy": self.composition_strategy,
            "resolution_engine": self.resolution_engine,
            "requires_approval": self.requires_approval,
            "license_spdx": self.license_spdx,
            "license_policy": self.license_policy,
            "chassis_conflicts": self.chassis_conflicts,
            "declarations": self.declarations,
            "deferred": self.deferred,
            "notes": self.notes,
        }


def _strip_jsonc(text: str) -> str:
    """Remove // and /* */ comments and trailing commas from a tsconfig."""
    without_block = re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)
    without_line = re.sub(r"(^|[^:])//.*$", r"\1", without_block, flags=re.MULTILINE)
    return re.sub(r",(\s*[}\]])", r"\1", without_line)


def tsconfig_aliases(texts: dict[str, str]) -> dict[str, list[str]]:
    """Read compilerOptions.paths into ``pattern -> target templates``."""
    raw = texts.get("tsconfig.json")
    if not raw:
        return {}
    try:
        document = json.loads(raw)
    except json.JSONDecodeError:
        try:
            document = json.loads(_strip_jsonc(raw))
        except json.JSONDecodeError:
            return {}
    if not isinstance(document, dict):
        return {}
    options = document.get("compilerOptions") or {}
    paths = options.get("paths") or {}
    aliases: dict[str, list[str]] = {}
    for pattern, targets in paths.items():
        if isinstance(targets, list):
            aliases[str(pattern)] = [str(target) for target in targets]
    return aliases


def _alias_candidates(specifier: str, aliases: dict[str, list[str]]) -> list[str]:
    candidates: list[str] = []
    for pattern, targets in aliases.items():
        if "*" in pattern:
            prefix, _, suffix = pattern.partition("*")
            if specifier.startswith(prefix) and specifier.endswith(suffix):
                middle = specifier[len(prefix) : len(specifier) - len(suffix) if suffix else None]
                for target in targets:
                    candidates.append(target.replace("*", middle))
        elif specifier == pattern:
            candidates.extend(targets)
    return candidates


def resolve_import(
    specifier: str,
    from_path: str,
    known: dict[str, str],
    aliases: dict[str, list[str]] | None = None,
) -> str | None:
    """Resolve a relative or aliased internal import to a known file path."""
    if specifier.startswith("."):
        base = posixpath.normpath(posixpath.join(posixpath.dirname(from_path), specifier))
        bases = [base]
    else:
        bases = _alias_candidates(specifier, aliases or {})
    for base in bases:
        candidates = [base]
        stem, extension = posixpath.splitext(base)
        if extension in {".js", ".jsx", ".mjs", ".cjs"}:
            # TypeScript sources are often imported with their emitted .js specifier.
            candidates.extend(
                f"{stem}{alt}" for alt in (".ts", ".tsx", ".mts", ".js", ".mjs", ".cjs")
            )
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
    target_license: str | None = None,
    composition_strategy: str = "extract",
    semantic: TypeScriptClosure | None = None,
    chassis: TargetChassis | dict[str, Any] | None = None,
) -> ExtractionPlan:
    plan = ExtractionPlan(
        module_id=module_id,
        license_spdx=license_spdx,
        composition_strategy=composition_strategy,
    )
    known = {path: language for path in texts if (language := language_for(path)) != "unknown"}
    aliases = tsconfig_aliases(texts)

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
        plan.requires_approval = _license_requires_approval(
            plan, license_spdx, target_license, composition_strategy
        )
        return plan

    closure: set[str] = set()
    externals: set[str] = set()

    if semantic is not None and semantic.files:
        plan.resolution_engine = "typescript"
        plan.declarations = sorted(semantic.declarations)
        plan.entry_points = [entry for entry in semantic.entry_points if entry in known] or supported
        closure = {path for path in semantic.files if path in known}
        unsupported = sorted(
            path for path in semantic.files if path in known and language_for(path) not in SUPPORTED_LANGUAGES
        )
        plan.deferred.extend(unsupported)
        externals = {name for name in semantic.external_packages if name}
        if semantic.unresolved:
            plan.notes.append(
                f"compiler could not resolve: {', '.join(sorted(semantic.unresolved)[:5])}"
            )
    else:
        queue: deque[str] = deque(supported)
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
                resolved = resolve_import(specifier, path, known, aliases)
                if resolved is not None:
                    if resolved not in closure:
                        queue.append(resolved)
                    continue
                package = _package_name(specifier)
                if package:
                    externals.add(package)
        plan.entry_points = supported

    env_vars: set[str] = set()
    for path in closure:
        text = texts.get(path, "")
        for match in re.finditer(r"process\.env\.([A-Z0-9_]+)", text):
            env_vars.add(match.group(1))
        for match in re.finditer(r"os\.environ(?:\.get)?\(\s*['\"]([A-Z0-9_]+)['\"]", text):
            env_vars.add(match.group(1))

    plan.files = sorted(closure)
    plan.external_packages = sorted(externals)
    plan.env_vars = sorted(env_vars)
    plan.strategy = _strategy_for(len(plan.files))

    conflicts: list[ChassisConflict] = detect_chassis_conflicts(plan.external_packages, chassis)
    plan.chassis_conflicts = [conflict.as_dict() for conflict in conflicts]
    if conflicts:
        plan.notes.append(
            "target chassis conflict: "
            + ", ".join(sorted({conflict.package for conflict in conflicts}))
        )

    plan.requires_approval = _license_requires_approval(
        plan, license_spdx, target_license, composition_strategy
    ) or bool(conflicts)
    return plan


def _license_requires_approval(
    plan: ExtractionPlan,
    license_spdx: str | None,
    target_license: str | None,
    composition_strategy: str,
) -> bool:
    if target_license:
        decision = evaluate_license_policy(
            target_license,
            [license_spdx],
            composition_strategy,
        )
        plan.license_policy = decision.as_dict()
        if decision.requires_approval:
            plan.notes.append(decision.reason)
        return decision.requires_approval
    plan.license_policy = {
        "allowed": license_status(license_spdx) is LicenseStatus.ALLOWED,
        "requires_approval": license_status(license_spdx) is not LicenseStatus.ALLOWED,
        "reason": "legacy license classification (no target license supplied)",
        "target_license": None,
        "strategy": composition_strategy,
    }
    if license_status(license_spdx) is not LicenseStatus.ALLOWED:
        plan.notes.append("license is unclear or restricts reuse; approval required")
        return True
    return False
