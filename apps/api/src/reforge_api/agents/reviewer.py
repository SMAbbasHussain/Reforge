"""Reviewer Agent: independent read-only review of final diff, architecture, and attribution.

Implements PRD FR-40 and Architecture §14.2 / ADR 0008. Never mutates the workspace.
"""

from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path
from typing import Any

from reforge_observability import get_logger

from reforge_api.agents.contracts import ReviewerFinding, ReviewerInput, ReviewerOutput
from reforge_api.compatibility.chassis import detect_chassis_conflicts
from reforge_api.providers.llm.base import LLMProvider, LLMProviderError

log = get_logger(__name__)

_SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("private_key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
    ("aws_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("github_pat", re.compile(r"\bgh[pousr]_[A-Za-z0-9_]{30,}\b")),
    ("openrouter_key", re.compile(r"\bsk-or-v1-[A-Za-z0-9]{20,}\b")),
    ("openai_key", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9]{24,}\b")),
)
_IGNORED_DIRS = {".git", "node_modules", "dist"}


def _check_attribution(workspace_root: Path, manifest: dict[str, Any]) -> tuple[bool, list[ReviewerFinding]]:
    findings: list[ReviewerFinding] = []
    extracted_files = manifest.get("files") or []
    if not extracted_files:
        return True, findings

    notices_path = workspace_root / "THIRD_PARTY_NOTICES.md"
    if not notices_path.is_file():
        findings.append(
            ReviewerFinding(
                severity="high",
                category="attribution",
                path="THIRD_PARTY_NOTICES.md",
                message="Extracted third-party files exist but THIRD_PARTY_NOTICES.md is missing.",
            )
        )
        return False, findings

    notices_text = notices_path.read_text(encoding="utf-8", errors="replace")
    missing_repos: set[str] = set()
    for record in extracted_files:
        if not isinstance(record, dict):
            continue
        repo = str(record.get("repository") or "")
        commit = str(record.get("commit_sha") or "")
        if not repo or not commit:
            findings.append(
                ReviewerFinding(
                    severity="high",
                    category="attribution",
                    path=str(record.get("destination_path") or ""),
                    message="Extracted file provenance is missing repository URL or commit SHA.",
                )
            )
            continue
        if repo not in notices_text:
            missing_repos.add(repo)

    for repo in sorted(missing_repos):
        findings.append(
            ReviewerFinding(
                severity="medium",
                category="attribution",
                path="THIRD_PARTY_NOTICES.md",
                message=f"Upstream repository {repo} is not listed in THIRD_PARTY_NOTICES.md.",
            )
        )
    return not findings, findings


def _check_chassis_conformance(
    workspace_root: Path, target_chassis: dict[str, Any]
) -> tuple[bool, list[ReviewerFinding]]:
    findings: list[ReviewerFinding] = []
    pkg_path = workspace_root / "package.json"
    if not pkg_path.is_file():
        return True, findings
    try:
        pkg = json.loads(pkg_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return True, findings
    deps: list[str] = []
    for section in ("dependencies", "devDependencies"):
        entries = pkg.get(section)
        if isinstance(entries, dict):
            deps.extend(str(name) for name in entries)

    conflicts = detect_chassis_conflicts(deps, target_chassis or None)
    for conflict in conflicts:
        findings.append(
            ReviewerFinding(
                severity="high",
                category="architecture",
                path="package.json",
                message=(
                    f"Chassis conflict ({conflict.kind}): package '{conflict.package}' "
                    f"conflicts with allowed {conflict.allowed}."
                ),
            )
        )
    return not findings, findings


def _check_secret_leakage(workspace_root: Path) -> list[ReviewerFinding]:
    findings: list[ReviewerFinding] = []
    if not workspace_root.exists():
        return findings
    for path in sorted(workspace_root.rglob("*")):
        if not path.is_file() or set(path.parts) & _IGNORED_DIRS:
            continue
        if path.stat().st_size > 200_000:
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        rel = path.relative_to(workspace_root).as_posix()
        for label, pattern in _SECRET_PATTERNS:
            if pattern.search(text):
                findings.append(
                    ReviewerFinding(
                        severity="critical",
                        category="security",
                        path=rel,
                        message=f"Potential secret ({label}) detected in assembled workspace file.",
                    )
                )
                break
    return findings


class ReviewerAgent:
    """Independent read-only reviewer for architecture conformance, attribution, and security."""

    def __init__(self, llm: LLMProvider | None = None) -> None:
        self.llm = llm

    async def review(self, request: ReviewerInput) -> ReviewerOutput:
        workspace_root = Path(request.workspace_path)
        findings: list[ReviewerFinding] = []

        attribution_ok, attr_findings = _check_attribution(workspace_root, request.build_manifest)
        findings.extend(attr_findings)

        architecture_ok, arch_findings = _check_chassis_conformance(
            workspace_root, request.target_chassis
        )
        findings.extend(arch_findings)

        secret_findings = _check_secret_leakage(workspace_root)
        findings.extend(secret_findings)

        validation = request.build_manifest.get("validation") or {}
        if isinstance(validation, dict) and validation.get("build_passed") is False:
            findings.append(
                ReviewerFinding(
                    severity="high",
                    category="validation",
                    message="Build manifest reports that validation did not pass.",
                )
            )

        if self.llm is not None:
            try:
                summary_prompt = json.dumps(
                    {
                        "target": request.build_manifest.get("target", {}),
                        "module_composition": request.build_manifest.get("module_composition", {}),
                        "sources": len(request.build_manifest.get("sources") or []),
                        "files": len(request.build_manifest.get("files") or []),
                        "generated_files": len(request.build_manifest.get("generated_files") or []),
                        "validation": validation,
                        "deterministic_findings": [f.model_dump(mode="json") for f in findings],
                        "diff_excerpt": request.diff[:4000],
                    },
                    indent=2,
                )
                payload = await asyncio.wait_for(
                    self.llm.complete_json(
                        task="review",
                        system=(
                            "You are Reforge's independent read-only ReviewerAgent. Inspect the build "
                            "manifest summary and deterministic findings. Report any additional "
                            "architecture, attribution, or security findings."
                        ),
                        user=summary_prompt,
                        schema_hint={
                            "verdict": "pass|needs_changes|fail",
                            "findings": [
                                {
                                    "severity": "info|low|medium|high|critical",
                                    "category": "string",
                                    "message": "string",
                                }
                            ],
                        },
                    ),
                    timeout=15.0,
                )
                raw_findings = payload.get("findings")
                if isinstance(raw_findings, list):
                    for item in raw_findings[:10]:
                        if not isinstance(item, dict) or not item.get("message"):
                            continue
                        severity = str(item.get("severity") or "info")
                        if severity not in {"info", "low", "medium", "high", "critical"}:
                            severity = "info"
                        findings.append(
                            ReviewerFinding(
                                severity=severity,  # type: ignore[arg-type]
                                category=str(item.get("category") or "review"),
                                path=str(item["path"]) if item.get("path") else None,
                                message=str(item["message"])[:500],
                            )
                        )
            except (TimeoutError, LLMProviderError, ValueError, TypeError) as exc:
                log.warning("reviewer_llm_failed", error=str(exc) or type(exc).__name__)

        severities = {finding.severity for finding in findings}
        if "critical" in severities or not attribution_ok or not architecture_ok:
            verdict = "fail"
        elif "high" in severities or "medium" in severities:
            verdict = "needs_changes"
        else:
            verdict = "pass"

        return ReviewerOutput(
            verdict=verdict,  # type: ignore[arg-type]
            findings=findings,
            attribution_complete=attribution_ok,
            architecture_conformant=architecture_ok,
        )
