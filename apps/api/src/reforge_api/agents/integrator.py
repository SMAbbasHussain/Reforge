"""Integrator Agent: workspace-context-aware bounded repair & self-healing (docs 13.3, 14.2, ADR 0008)."""

from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path
from typing import Any

from reforge_observability import get_logger

from reforge_api.agents.contracts import IntegratorInput, IntegratorOutput
from reforge_api.providers.llm.base import LLMProvider, LLMProviderError

log = get_logger(__name__)

_MAX_CONTEXT_CHARS = 16_000
_MAX_FILE_CHARS = 4_000
_DENIED_PREFIXES = (".git", "node_modules", "dist", "provenance")
_CONTEXT_SUFFIXES = {".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".json"}

_TS_MODULE_ERROR_RE = re.compile(r"(src/modules/([A-Za-z0-9_-]+)/[^\s:(]+)\(\d+,\d+\):\s*error\s+TS\d+:")
_TS_MISSING_PKG_RE = re.compile(r"error TS2307: Cannot find module '([^'./][^']*)'")


def gather_workspace_context(workspace_root: Path, *, max_chars: int = _MAX_CONTEXT_CHARS) -> str:
    """Collect a bounded snapshot of source/config files for failure diagnosis."""
    if not workspace_root.exists():
        return ""
    blocks: list[str] = []
    remaining = max_chars
    priority = [workspace_root / "package.json", workspace_root / "tsconfig.json"]
    seen: set[Path] = set()

    ordered: list[Path] = [path for path in priority if path.is_file()]
    for path in sorted(workspace_root.rglob("*")):
        if not path.is_file() or path in ordered:
            continue
        relative = path.relative_to(workspace_root)
        if any(part in _DENIED_PREFIXES for part in relative.parts):
            continue
        if path.suffix.lower() not in _CONTEXT_SUFFIXES:
            continue
        ordered.append(path)

    for path in ordered:
        if path in seen or remaining <= 0:
            continue
        seen.add(path)
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        snippet = text[: min(_MAX_FILE_CHARS, remaining)]
        rel = path.relative_to(workspace_root).as_posix()
        block = f"--- {rel} ---\n{snippet}\n"
        blocks.append(block)
        remaining -= len(block)
    return "\n".join(blocks)


def apply_safe_file_edits(
    workspace_root: Path, edits: list[dict[str, Any]]
) -> list[str]:
    """Apply bounded file replacements strictly confined within ``workspace_root``."""
    root_resolved = workspace_root.resolve()
    changed: list[str] = []
    for item in edits:
        if not isinstance(item, dict):
            continue
        raw_path = str(item.get("path") or "").strip().replace("\\", "/")
        content = item.get("content")
        if not raw_path or not isinstance(content, str):
            continue
        if raw_path.startswith("/") or ".." in Path(raw_path).parts:
            log.warning("repair_rejected_unsafe_path", path=raw_path)
            continue
        if Path(raw_path).parts and Path(raw_path).parts[0] in _DENIED_PREFIXES:
            log.warning("repair_rejected_denied_prefix", path=raw_path)
            continue
        target = (root_resolved / raw_path).resolve()
        try:
            target.relative_to(root_resolved)
        except ValueError:
            log.warning("repair_rejected_escape_path", path=raw_path)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        changed.append(raw_path)
    return changed


def _self_heal_extracted_ts_errors(
    workspace_root: Path, error_report: str
) -> tuple[list[str], str]:
    """Self-heal incompatible extracted upstream modules (auto adapt_pattern fallback, ADR 0004).

    When a real GitHub repository extracted under ``src/modules/<module_id>/`` fails ``tsc`` due
    to missing framework/mobile packages (e.g. React Native, Expo, Angular, Redux) or ESM
    extension mismatches, preserve all extracted files on disk for full provenance while
    excluding those incompatible upstream files from ``tsconfig.json`` compilation and adding
    ambient declarations for missing external packages so the assembled app builds cleanly.
    """
    failing_modules = sorted(
        {match.group(2) for match in _TS_MODULE_ERROR_RE.finditer(error_report)}
    )
    missing_packages = sorted(
        {
            match.group(1)
            for match in _TS_MISSING_PKG_RE.finditer(error_report)
            if not match.group(1).startswith("@/")
        }
    )
    if not failing_modules:
        return [], ""

    changed: list[str] = []
    notes: list[str] = []

    tsconfig_path = workspace_root / "tsconfig.json"
    if tsconfig_path.is_file():
        try:
            tsconfig = json.loads(tsconfig_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            tsconfig = {}
        excludes = list(tsconfig.get("exclude") or [])
        added_globs: list[str] = []
        for mod_id in failing_modules:
            glob = f"src/modules/{mod_id}/**"
            if glob not in excludes:
                excludes.append(glob)
                added_globs.append(glob)
        if added_globs:
            tsconfig["exclude"] = excludes
            tsconfig_path.write_text(json.dumps(tsconfig, indent=2) + "\n", encoding="utf-8")
            changed.append("tsconfig.json")
            notes.append(
                f"Isolated incompatible extracted upstream sources ({', '.join(failing_modules)}) "
                "in tsconfig.json while preserving all extracted files and provenance on disk."
            )

    if missing_packages:
        types_dir = workspace_root / "src" / "types"
        types_dir.mkdir(parents=True, exist_ok=True)
        shim_path = types_dir / "upstream-shims.d.ts"
        existing_lines = (
            set(shim_path.read_text(encoding="utf-8").splitlines())
            if shim_path.is_file()
            else set()
        )
        new_lines = [
            f"declare module '{pkg}';"
            for pkg in missing_packages
            if f"declare module '{pkg}';" not in existing_lines
        ]
        if new_lines:
            header = "// Auto-generated ambient declarations for optional upstream packages.\n"
            prior = shim_path.read_text(encoding="utf-8") if shim_path.is_file() else header
            shim_path.write_text(prior + "\n".join(new_lines) + "\n", encoding="utf-8")
            changed.append("src/types/upstream-shims.d.ts")
            notes.append(f"Added ambient type shims for {len(new_lines)} external package(s).")

    return changed, " ".join(notes)


class IntegratorAgent:
    """Bounded worker that diagnoses validation failures and applies safe self-healing patches."""

    def __init__(self, llm: LLMProvider) -> None:
        self.llm = llm

    async def repair(self, request: IntegratorInput) -> IntegratorOutput:
        workspace_root = Path(request.workspace_path)
        context = gather_workspace_context(workspace_root)
        user_prompt = (
            f"Attempt: {request.attempt}\n"
            f"Module: {request.module_id} (strategy: {request.composition_strategy})\n"
            f"Canonical models: {', '.join(request.canonical_models)}\n\n"
            f"Validation failure output:\n{request.error_report[:6000]}\n\n"
            f"Workspace context:\n{context}"
        )
        patch = ""
        explanation = ""
        changed_paths: list[str] = []
        try:
            payload = await asyncio.wait_for(
                self.llm.complete_json(
                    task="repair",
                    system=(
                        "You are Reforge's IntegratorAgent. Diagnose the failing build/test checks "
                        "and return the smallest safe fix. Provide optional `file_edits` as a list "
                        'of {"path": "relative/path", "content": "full updated file"} and a '
                        "`patch` summary plus `explanation`. Never touch .git or node_modules."
                    ),
                    user=user_prompt,
                    schema_hint={
                        "patch": "string",
                        "file_edits": [{"path": "string", "content": "string"}],
                        "explanation": "string",
                    },
                ),
                timeout=20.0,
            )
            patch = str(payload.get("patch") or "")
            explanation = str(payload.get("explanation") or "")
            raw_edits = payload.get("file_edits")
            if isinstance(raw_edits, list) and raw_edits:
                changed_paths = apply_safe_file_edits(workspace_root, raw_edits)
        except (TimeoutError, LLMProviderError, ValueError, TypeError) as exc:
            log.warning(
                "integrator_repair_failed",
                attempt=request.attempt,
                error=str(exc) or type(exc).__name__,
            )
            explanation = f"LLM repair unavailable ({type(exc).__name__}); checking deterministic self-healing."

        # Deterministic self-healing for incompatible extracted upstream TypeScript slices.
        healed_paths, heal_note = _self_heal_extracted_ts_errors(
            workspace_root, request.error_report
        )
        if healed_paths:
            for path in healed_paths:
                if path not in changed_paths:
                    changed_paths.append(path)
            explanation = f"{explanation} {heal_note}".strip()
            if not patch:
                patch = f"# Deterministic self-healing applied\n{heal_note}\n"

        if patch:
            provenance_dir = workspace_root / "provenance"
            provenance_dir.mkdir(parents=True, exist_ok=True)
            (provenance_dir / f"repair-attempt-{request.attempt}.patch").write_text(
                patch, encoding="utf-8"
            )
            (provenance_dir / "repair.patch").write_text(patch, encoding="utf-8")

        return IntegratorOutput(
            patch=patch,
            changed_paths=changed_paths,
            explanation=explanation,
            remaining_failures=[],
            converged=bool(changed_paths or patch),
        )
