"""Dependency conflict detection (docs 12.4).

Conflicts are reported, never silently forced: the orchestrator records them and
raises an approval request when a conflict would change the approved
architecture or licensing assumptions.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from reforge_provenance import LicenseStatus, license_status

MAJOR_RE = re.compile(r"(\d+)")


def major_of(version_range: str) -> str | None:
    match = MAJOR_RE.search(version_range or "")
    return match.group(1) if match else None


@dataclass
class DependencyEdge:
    name: str
    version_range: str
    kind: str
    origin_module: str
    license: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "version_range": self.version_range,
            "kind": self.kind,
            "origin_module": self.origin_module,
            "license": self.license,
        }


@dataclass
class DependencyConflict:
    name: str
    kind: str
    reason: str
    majors: list[str] = field(default_factory=list)
    origins: list[str] = field(default_factory=list)
    requires_approval: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "kind": self.kind,
            "reason": self.reason,
            "majors": self.majors,
            "origins": self.origins,
            "requires_approval": self.requires_approval,
        }


def edges_from_analyses(
    analyses: list[tuple[str, Any]],
) -> list[DependencyEdge]:
    """Flatten per-module dependency lists into one graph."""
    edges: list[DependencyEdge] = []
    for module_id, analysis in analyses:
        for dependency in getattr(analysis, "dependencies", []) or []:
            if not isinstance(dependency, dict):
                continue
            name = str(dependency.get("name") or "").strip()
            if not name:
                continue
            edges.append(
                DependencyEdge(
                    name=name,
                    version_range=str(dependency.get("version_range") or "*"),
                    kind=str(dependency.get("kind") or "runtime"),
                    origin_module=module_id,
                    license=dependency.get("license"),
                )
            )
    return edges


def detect_conflicts(edges: list[DependencyEdge]) -> list[DependencyConflict]:
    grouped: dict[str, list[DependencyEdge]] = {}
    for edge in edges:
        grouped.setdefault(edge.name.lower(), []).append(edge)

    conflicts: list[DependencyConflict] = []
    for name, group in sorted(grouped.items()):
        majors = sorted({major for edge in group if (major := major_of(edge.version_range))})
        origins = sorted({edge.origin_module for edge in group})
        if len(majors) > 1:
            conflicts.append(
                DependencyConflict(
                    name=name,
                    kind="version",
                    reason=f"incompatible major versions required: {', '.join(majors)}",
                    majors=majors,
                    origins=origins,
                    requires_approval=True,
                )
            )
        for edge in group:
            if edge.license and license_status(edge.license) is LicenseStatus.DENIED:
                conflicts.append(
                    DependencyConflict(
                        name=name,
                        kind="license",
                        reason=f"dependency license {edge.license} is not reusable",
                        majors=majors,
                        origins=[edge.origin_module],
                        requires_approval=True,
                    )
                )
    return conflicts


def merged_dependencies(
    edges: list[DependencyEdge], conflicts: list[DependencyConflict]
) -> dict[str, str]:
    """Merge compatible ranges; conflicting packages are excluded and reported."""
    blocked = {
        conflict.name.lower() for conflict in conflicts if conflict.kind in {"version", "license"}
    }
    merged: dict[str, str] = {}
    for edge in edges:
        key = edge.name.lower()
        if key in blocked:
            continue
        if edge.kind != "runtime":
            continue
        merged.setdefault(edge.name, edge.version_range)
    return merged
