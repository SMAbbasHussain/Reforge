"""Post-verification codebase cleanup: remove unused files, dead references, and build clutter."""

from __future__ import annotations

import json
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from reforge_observability import get_logger

log = get_logger(__name__)

_SKIP_DIRS = frozenset({".git", "node_modules"})
_SOURCE_SUFFIXES = frozenset({".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs"})
_JUNK_FILENAMES = frozenset({".DS_Store", "Thumbs.db", "desktop.ini"})
_JUNK_SUFFIXES = (".tmp", ".bak", ".orig", ".tsbuildinfo", ".log")

_EXCLUDED_MODULE_RE = re.compile(r"^src/modules/([A-Za-z0-9_-]+)(?:/\*\*|/.*)?$")
_IMPORT_LINE_RE = re.compile(
    r"""^\s*(?:import|export)\b[^;\n]*?\bfrom\s+['"](\.[^'"]+)['"]\s*;?\s*$"""
)
_SIDE_EFFECT_IMPORT_RE = re.compile(r"""^\s*import\s+['"](\.[^'"]+)['"]\s*;?\s*$""")
_DECLARE_MODULE_RE = re.compile(r"""^\s*declare\s+module\s+['"]([^'"]+)['"]\s*;\s*$""")
_ANY_IMPORT_SPEC_RE = re.compile(
    r"""(?:import|export)\b[^;\n]*?\bfrom\s+['"]([^'"]+)['"]|import\s*\(\s*['"]([^'"]+)['"]\s*\)|require\s*\(\s*['"]([^'"]+)['"]\s*\)"""
)


@dataclass
class CleanupReport:
    removed_files: list[str] = field(default_factory=list)
    removed_modules: list[str] = field(default_factory=list)
    pruned_references: list[dict[str, str]] = field(default_factory=list)
    removed_shims: list[str] = field(default_factory=list)
    removed_directories: list[str] = field(default_factory=list)
    summary: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "removed_files": self.removed_files,
            "removed_modules": self.removed_modules,
            "pruned_references": self.pruned_references,
            "removed_shims": self.removed_shims,
            "removed_directories": self.removed_directories,
            "removed_file_count": len(self.removed_files),
            "pruned_reference_count": len(self.pruned_references),
            "summary": self.summary,
        }


def _rel(root: Path, path: Path) -> str:
    return path.relative_to(root).as_posix()


def _resolve_relative_import(source_file: Path, specifier: str, root: Path) -> Path | None:
    """Resolve a local TS/JS import specifier (including NodeNext .js -> .ts) against disk."""
    base = (source_file.parent / specifier).resolve()
    try:
        base.relative_to(root.resolve())
    except ValueError:
        return None

    candidates: list[Path] = [base]
    suffix = base.suffix.lower()
    if suffix == ".js":
        candidates.extend(
            [
                base.with_suffix(".ts"),
                base.with_suffix(".tsx"),
                base.with_suffix(".mjs"),
                base.with_suffix(".d.ts"),
            ]
        )
    elif suffix == ".mjs":
        candidates.append(base.with_suffix(".mts"))
    elif suffix == ".cjs":
        candidates.append(base.with_suffix(".cts"))
    elif not suffix:
        candidates.extend(
            [
                base.with_suffix(".ts"),
                base.with_suffix(".tsx"),
                base.with_suffix(".js"),
                base.with_suffix(".mjs"),
                base.with_suffix(".json"),
                base / "index.ts",
                base / "index.tsx",
                base / "index.js",
                base / "index.mjs",
            ]
        )
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def _is_protected_source(rel_path: str, active_modules: set[str]) -> bool:
    if rel_path in {
        "src/index.ts",
        "src/modules/index.ts",
        "server.mjs",
    }:
        return True
    if rel_path.startswith(("src/contracts/", "src/adapters/", "src/types/", "tests/", "dist/")):
        return True
    if rel_path.startswith("src/modules/"):
        parts = rel_path.split("/")
        if len(parts) >= 3 and parts[2] in active_modules:
            return True
    return False


def _reachable_from_roots(root: Path, active_modules: set[str]) -> set[str]:
    """Compute all workspace files reachable via relative imports from protected entry points."""
    seeds: list[Path] = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        rel = _rel(root, path)
        if any(part in _SKIP_DIRS for part in path.relative_to(root).parts):
            continue
        if path.suffix.lower() not in _SOURCE_SUFFIXES:
            continue
        if _is_protected_source(rel, active_modules):
            seeds.append(path)

    visited: set[str] = set()
    queue = list(seeds)
    while queue:
        current = queue.pop()
        rel = _rel(root, current)
        if rel in visited:
            continue
        visited.add(rel)
        try:
            text = current.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for match in _ANY_IMPORT_SPEC_RE.finditer(text):
            spec = next((group for group in match.groups() if group), "")
            if not spec or not spec.startswith("."):
                continue
            target = _resolve_relative_import(current, spec, root)
            if target is not None and _rel(root, target) not in visited:
                queue.append(target)
    return visited


def _remove_file(root: Path, path: Path, report: CleanupReport) -> None:
    if not path.is_file():
        return
    rel = _rel(root, path)
    path.unlink(missing_ok=True)
    if rel not in report.removed_files:
        report.removed_files.append(rel)


def _prune_empty_dirs(root: Path, report: CleanupReport) -> None:
    dirs = sorted(
        (
            path
            for path in root.rglob("*")
            if path.is_dir() and not (set(path.relative_to(root).parts) & _SKIP_DIRS)
        ),
        key=lambda p: len(p.parts),
        reverse=True,
    )
    for directory in dirs:
        try:
            if not any(directory.iterdir()):
                directory.rmdir()
                report.removed_directories.append(_rel(root, directory))
        except OSError:
            continue


def cleanup_workspace(
    root: Path,
    *,
    active_modules: set[str] | None = None,
) -> CleanupReport:
    """Clean unused files, excluded broken upstream slices, temp patches, and stale references."""
    report = CleanupReport()
    if not root.exists():
        report.summary = "Workspace directory does not exist; nothing to clean."
        return report

    active = set(active_modules or set())

    # 1. Remove modules explicitly excluded from tsconfig.json during self-healing repair
    #    (dead extracted upstream slices that could not compile).
    tsconfig_path = root / "tsconfig.json"
    excluded_modules: set[str] = set()
    if tsconfig_path.is_file():
        try:
            tsconfig = json.loads(tsconfig_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            tsconfig = None
        if isinstance(tsconfig, dict) and isinstance(tsconfig.get("exclude"), list):
            kept_excludes: list[str] = []
            for entry in tsconfig["exclude"]:
                text_entry = str(entry).strip()
                match = _EXCLUDED_MODULE_RE.match(text_entry)
                if match:
                    mod_id = match.group(1)
                    excluded_modules.add(mod_id)
                    mod_dir = root / "src" / "modules" / mod_id
                    if mod_dir.is_dir():
                        for file_path in sorted(mod_dir.rglob("*")):
                            if file_path.is_file():
                                _remove_file(root, file_path, report)
                        shutil.rmtree(mod_dir, ignore_errors=True)
                    report.pruned_references.append(
                        {
                            "file": "tsconfig.json",
                            "reference": text_entry,
                            "reason": f"removed stale exclude entry for deleted incompatible module '{mod_id}'",
                        }
                    )
                else:
                    kept_excludes.append(text_entry)
            if excluded_modules:
                if kept_excludes:
                    tsconfig["exclude"] = kept_excludes
                else:
                    tsconfig.pop("exclude", None)
                tsconfig_path.write_text(json.dumps(tsconfig, indent=2) + "\n", encoding="utf-8")
                active -= excluded_modules
                report.removed_modules.extend(sorted(excluded_modules))

    # 2. Remove temporary repair patches, OS junk, temp/backup files, and redundant duplicate index.html.
    provenance_dir = root / "provenance"
    if provenance_dir.is_dir():
        for patch_file in sorted(provenance_dir.glob("repair*.patch")):
            _remove_file(root, patch_file, report)

    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        rel_parts = path.relative_to(root).parts
        if any(part in _SKIP_DIRS for part in rel_parts):
            continue
        if path.name in _JUNK_FILENAMES or path.name.lower().endswith(_JUNK_SUFFIXES):
            _remove_file(root, path, report)

    app_html = root / "public" / "app.html"
    index_html = root / "public" / "index.html"
    if app_html.is_file() and index_html.is_file():
        try:
            if app_html.read_bytes() == index_html.read_bytes():
                _remove_file(root, index_html, report)
        except OSError:
            pass

    # 3. Remove unreferenced/orphan source files under src/ that are neither protected nor reachable.
    if active_modules is not None:
        modules_root = root / "src" / "modules"
        if modules_root.is_dir():
            for child in sorted(modules_root.iterdir()):
                if child.is_dir() and child.name not in active:
                    for file_path in sorted(child.rglob("*")):
                        if file_path.is_file():
                            _remove_file(root, file_path, report)
                    if child.name not in report.removed_modules:
                        report.removed_modules.append(child.name)

    reachable = _reachable_from_roots(root, active)
    src_root = root / "src"
    if src_root.is_dir():
        for path in sorted(src_root.rglob("*")):
            if not path.is_file() or path.suffix.lower() not in _SOURCE_SUFFIXES:
                continue
            rel = _rel(root, path)
            if rel not in reachable and not _is_protected_source(rel, active):
                _remove_file(root, path, report)

    # 4. Prune unused ambient declarations in src/types/upstream-shims.d.ts.
    shim_path = root / "src" / "types" / "upstream-shims.d.ts"
    if shim_path.is_file():
        referenced_pkgs: set[str] = set()
        for path in sorted(root.rglob("*")):
            if not path.is_file() or path == shim_path:
                continue
            if any(part in _SKIP_DIRS for part in path.relative_to(root).parts):
                continue
            if path.suffix.lower() not in _SOURCE_SUFFIXES:
                continue
            try:
                text = path.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            for match in _ANY_IMPORT_SPEC_RE.finditer(text):
                spec = next((group for group in match.groups() if group), "")
                if spec and not spec.startswith("."):
                    referenced_pkgs.add(spec)

        kept_lines: list[str] = []
        remaining_decls = 0
        for line in shim_path.read_text(encoding="utf-8", errors="ignore").splitlines():
            m = _DECLARE_MODULE_RE.match(line)
            if m:
                pkg = m.group(1)
                if pkg in referenced_pkgs:
                    kept_lines.append(line)
                    remaining_decls += 1
                else:
                    report.removed_shims.append(pkg)
                    report.pruned_references.append(
                        {
                            "file": "src/types/upstream-shims.d.ts",
                            "reference": pkg,
                            "reason": "removed unused ambient module shim",
                        }
                    )
            else:
                kept_lines.append(line)
        if remaining_decls == 0:
            _remove_file(root, shim_path, report)
        elif report.removed_shims:
            shim_path.write_text("\n".join(kept_lines).rstrip() + "\n", encoding="utf-8")

    # 5. Prune broken/stale relative imports in remaining source files pointing to deleted files.
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in _SOURCE_SUFFIXES:
            continue
        rel_parts = path.relative_to(root).parts
        if any(part in _SKIP_DIRS or part == "dist" for part in rel_parts):
            continue
        try:
            original = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        lines = original.splitlines()
        new_lines: list[str] = []
        changed = False
        for line in lines:
            match = _IMPORT_LINE_RE.match(line) or _SIDE_EFFECT_IMPORT_RE.match(line)
            if match:
                spec = match.group(1)
                if _resolve_relative_import(path, spec, root) is None:
                    changed = True
                    report.pruned_references.append(
                        {
                            "file": _rel(root, path),
                            "reference": spec,
                            "reason": "removed stale import referencing a missing/removed file",
                        }
                    )
                    continue
            new_lines.append(line)
        if changed:
            path.write_text("\n".join(new_lines).rstrip() + "\n", encoding="utf-8")

    # 6. Keep src/modules/index.ts & src/index.ts module lists aligned when modules were removed.
    if report.removed_modules:
        removed_set = set(report.removed_modules)
        mod_index = root / "src" / "modules" / "index.ts"
        if mod_index.is_file():
            text = mod_index.read_text(encoding="utf-8")
            m_int = re.search(r"export const integratedModules = (\[.*?\]) as const;", text)
            m_def = re.search(r"export const deferredModules = (\[.*?\]) as const;", text)
            if m_int and m_def:
                try:
                    integrated = [m for m in json.loads(m_int.group(1)) if m not in removed_set]
                    deferred = sorted(set(json.loads(m_def.group(1))) | removed_set)
                    mod_index.write_text(
                        "// Modules integrated from approved upstream sources.\n"
                        f"export const integratedModules = {json.dumps(integrated)} as const;\n"
                        f"export const deferredModules = {json.dumps(deferred)} as const;\n",
                        encoding="utf-8",
                    )
                    report.pruned_references.append(
                        {
                            "file": "src/modules/index.ts",
                            "reference": ", ".join(sorted(removed_set)),
                            "reason": "moved removed incompatible module(s) out of integratedModules",
                        }
                    )
                except json.JSONDecodeError:
                    pass

        # Prune orphan compiled outputs in dist/modules/<removed_mod>
        for mod_id in report.removed_modules:
            dist_mod = root / "dist" / "modules" / mod_id
            if dist_mod.is_dir():
                for file_path in sorted(dist_mod.rglob("*")):
                    if file_path.is_file():
                        _remove_file(root, file_path, report)

    # 7. Prune empty directories left behind.
    _prune_empty_dirs(root, report)

    if report.removed_files or report.pruned_references or report.removed_directories:
        report.summary = (
            f"Cleaned {len(report.removed_files)} unused file(s), "
            f"{len(report.pruned_references)} stale reference(s), and "
            f"{len(report.removed_directories)} empty folder(s)."
        )
    else:
        report.summary = "Workspace is already clean — no unused files or stale references found."

    log.info(
        "codebase_cleanup_completed",
        removed_files=len(report.removed_files),
        pruned_references=len(report.pruned_references),
        removed_directories=len(report.removed_directories),
    )
    return report
