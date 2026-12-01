"""Reuse-surface classification and composition priority (Part 1).

A GitHub repository is not automatically an API, a package or a service. This
module classifies the *actual* integration surfaces a repository exposes using
only evidence that discovery already fetched (package manifest, tree paths and
README text):

* a documented hosted HTTP API (OpenAPI/Swagger contract or an API base URL),
* an SDK / client library,
* an installable package,
* a deployable upstream service (Docker/compose or a server start script),
* reusable source code.

The resulting rank is the mandatory composition priority: consume an existing
hosted API first, then install a package/SDK, then integrate a deployable
service, then reuse source, and only generate native code when nothing
reusable exists. ``choose_integration`` maps the best surface onto one of the
blueprint's legal composition strategies (``package``, ``extract``,
``adapt_pattern``, ``generate``) without inventing a new enum value.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import PurePosixPath
from typing import Any
from urllib.parse import urlparse

PACKAGE_STRATEGY = "package"
EXTRACT_STRATEGY = "extract"
ADAPT_STRATEGY = "adapt_pattern"
GENERATE_STRATEGY = "generate"

LEGAL_STRATEGIES = frozenset(
    {PACKAGE_STRATEGY, EXTRACT_STRATEGY, ADAPT_STRATEGY, GENERATE_STRATEGY}
)


class SurfaceKind(StrEnum):
    """Integration surfaces, ordered by the mandated composition priority."""

    HOSTED_API = "hosted_api"
    SDK = "sdk"
    PACKAGE = "package"
    SERVICE = "service"
    SOURCE = "source"


COMPOSITION_PRIORITY: tuple[SurfaceKind, ...] = (
    SurfaceKind.HOSTED_API,
    SurfaceKind.SDK,
    SurfaceKind.PACKAGE,
    SurfaceKind.SERVICE,
    SurfaceKind.SOURCE,
)

PRIORITY_RANK: dict[SurfaceKind, int] = {
    # Mandated priority: hosted API 1, package/SDK 2, deployable service 3,
    # reusable source 4, then generated adapter/implementation 5/6.
    SurfaceKind.HOSTED_API: 1,
    SurfaceKind.SDK: 2,
    SurfaceKind.PACKAGE: 2,
    SurfaceKind.SERVICE: 3,
    SurfaceKind.SOURCE: 4,
}

PRIORITY_LABELS: dict[SurfaceKind, str] = {
    SurfaceKind.HOSTED_API: "hosted external API",
    SurfaceKind.SDK: "SDK / client library",
    SurfaceKind.PACKAGE: "installable package",
    SurfaceKind.SERVICE: "deployable upstream service",
    SurfaceKind.SOURCE: "reusable source code",
}

API_SPEC_FILENAMES = frozenset(
    {
        "openapi.json",
        "openapi.yaml",
        "openapi.yml",
        "swagger.json",
        "swagger.yaml",
        "swagger.yml",
    }
)

SERVICE_FILENAMES = frozenset(
    {
        "dockerfile",
        "docker-compose.yml",
        "docker-compose.yaml",
        "compose.yml",
        "compose.yaml",
        "procfile",
        "fly.toml",
        "render.yaml",
        "railway.json",
    }
)

SOURCE_SUFFIXES = (".ts", ".tsx", ".js", ".mjs", ".cjs", ".py", ".go", ".rs")

_CREDENTIAL_TERMS = (
    "api key",
    "api_key",
    "apikey",
    "authorization: bearer",
    "bearer token",
    "access token",
)

_SDK_TERMS = ("sdk", "client library", "api client", "-sdk", "-client")

_URL_RE = re.compile(r"https?://[^\s)\]\"'<>]+", re.IGNORECASE)


@dataclass(frozen=True)
class IntegrationSurface:
    """One evidence-backed way of reusing an upstream repository."""

    kind: SurfaceKind
    confidence: float
    evidence: tuple[str, ...] = ()
    detail: dict[str, Any] = field(default_factory=dict)

    @property
    def priority(self) -> int:
        return PRIORITY_RANK[self.kind]

    def as_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind.value,
            "priority": self.priority,
            "label": PRIORITY_LABELS[self.kind],
            "confidence": round(self.confidence, 3),
            "evidence": list(self.evidence),
            "detail": dict(self.detail),
        }


@dataclass(frozen=True)
class IntegrationChoice:
    """The recommended way to compose a candidate into the application."""

    kind: SurfaceKind | None
    mode: str
    strategy: str
    priority: int
    rationale: str
    requires_credentials: bool = False
    deployable: bool = False
    detail: dict[str, Any] = field(default_factory=dict)

    @property
    def uses_reuse(self) -> bool:
        return self.kind is not None

    def as_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind.value if self.kind else None,
            "mode": self.mode,
            "strategy": self.strategy,
            "priority": self.priority,
            "rationale": self.rationale,
            "requires_credentials": self.requires_credentials,
            "deployable": self.deployable,
            "detail": dict(self.detail),
        }


def _paths(tree_paths: Iterable[str] | None) -> list[str]:
    cleaned: list[str] = []
    for path in tree_paths or ():
        value = str(path or "").replace("\\", "/").lstrip("./")
        if value:
            cleaned.append(value)
    return cleaned


def _manifest_strings(manifest: Mapping[str, Any], key: str) -> list[str]:
    value = manifest.get(key)
    if isinstance(value, Mapping):
        return [str(item) for item in value]
    if isinstance(value, (list, tuple, set)):
        return [str(item) for item in value]
    if isinstance(value, str) and value.strip():
        return [value.strip()]
    return []


def _api_urls(readme_text: str) -> list[str]:
    urls: list[str] = []
    for match in _URL_RE.finditer(readme_text or ""):
        url = match.group(0).rstrip(".,;:")
        parsed = urlparse(url)
        host = parsed.netloc.lower()
        path = parsed.path.lower()
        if (
            host.startswith("api.")
            or ".api." in host
            or path.startswith("/api")
            or "/graphql" in path
        ):
            if url not in urls:
                urls.append(url)
    return urls[:5]


def detect_surfaces(
    *,
    package_json: Mapping[str, Any] | None = None,
    tree_paths: Iterable[str] | None = None,
    readme_text: str = "",
    description: str = "",
    topics: Iterable[str] | None = None,
) -> list[IntegrationSurface]:
    """Classify every reuse surface supported by the inspection evidence."""
    manifest: Mapping[str, Any] = package_json or {}
    paths = _paths(tree_paths)
    readme = readme_text or ""
    readme_lower = readme.lower()
    description_lower = (description or "").lower()
    topic_text = " ".join(str(topic) for topic in (topics or ())).lower()
    keyword_text = " ".join(_manifest_strings(manifest, "keywords")).lower()
    signal_text = " ".join((description_lower, topic_text, keyword_text, str(manifest.get("name") or "").lower()))

    surfaces: list[IntegrationSurface] = []

    spec_paths = [
        path
        for path in paths
        if PurePosixPath(path).name.lower() in API_SPEC_FILENAMES
        or path.lower().endswith((".openapi.json", ".openapi.yaml"))
    ]
    api_urls = _api_urls(readme)
    if spec_paths:
        surfaces.append(
            IntegrationSurface(
                kind=SurfaceKind.HOSTED_API,
                confidence=0.93,
                evidence=(f"API contract: {spec_paths[0]}",),
                detail={"spec_paths": spec_paths[:3], "base_urls": api_urls},
            )
        )
    elif api_urls and any(term in readme_lower for term in _CREDENTIAL_TERMS):
        surfaces.append(
            IntegrationSurface(
                kind=SurfaceKind.HOSTED_API,
                confidence=0.74,
                evidence=(
                    f"documented API base URL: {api_urls[0]}",
                    "README documents API credentials",
                ),
                detail={"base_urls": api_urls},
            )
        )
    elif len(api_urls) >= 2:
        surfaces.append(
            IntegrationSurface(
                kind=SurfaceKind.HOSTED_API,
                confidence=0.6,
                evidence=(f"{len(api_urls)} documented API endpoints",),
                detail={"base_urls": api_urls},
            )
        )

    name = str(manifest.get("name") or "").strip()
    version = str(manifest.get("version") or "").strip()
    private = bool(manifest.get("private"))
    entrypoints = [
        key
        for key in ("main", "module", "exports", "types", "typings", "browser")
        if manifest.get(key)
    ]
    is_sdk = any(term in signal_text for term in _SDK_TERMS) or bool(
        manifest.get("types") or manifest.get("typings")
    )
    if name and version and not private:
        kind = SurfaceKind.SDK if is_sdk else SurfaceKind.PACKAGE
        evidence = [f"package manifest publishes {name}@{version}"]
        if entrypoints:
            evidence.append(f"entry points: {', '.join(entrypoints)}")
        if is_sdk:
            evidence.append("manifest or README describes an SDK / client library")
        surfaces.append(
            IntegrationSurface(
                kind=kind,
                confidence=0.92 if entrypoints else 0.7,
                evidence=tuple(evidence),
                detail={
                    "package": name,
                    "version": version,
                    "entrypoints": entrypoints,
                    "install": f"npm install {name}",
                },
            )
        )

    scripts = manifest.get("scripts")
    script_names = (
        {str(key).lower() for key in scripts}
        if isinstance(scripts, Mapping)
        else set()
    )
    service_files = [
        path for path in paths if PurePosixPath(path).name.lower() in SERVICE_FILENAMES
    ]
    server_entries = [
        path
        for path in paths
        if PurePosixPath(path).name.lower()
        in {
            "server.ts",
            "server.js",
            "server.mjs",
            "main.go",
            "app.py",
            "main.py",
        }
    ]
    if service_files:
        surfaces.append(
            IntegrationSurface(
                kind=SurfaceKind.SERVICE,
                confidence=0.84,
                evidence=(f"deployable service definition: {service_files[0]}",),
                detail={"service_files": service_files[:3]},
            )
        )
    elif ({"start", "serve", "dev"} & script_names) or server_entries or manifest.get("bin"):
        service_evidence: list[str] = []
        if script_names & {"start", "serve"}:
            service_evidence.append("package start/serve script")
        if server_entries:
            service_evidence.append(f"server entry point: {server_entries[0]}")
        if manifest.get("bin"):
            service_evidence.append("executable bin entry")
        surfaces.append(
            IntegrationSurface(
                kind=SurfaceKind.SERVICE,
                confidence=0.62,
                evidence=tuple(service_evidence),
                detail={
                    "server_entries": server_entries[:3],
                    "scripts": sorted(script_names & {"start", "serve", "dev"}),
                },
            )
        )

    source_files = [
        path
        for path in paths
        if path.lower().endswith(SOURCE_SUFFIXES)
        and "node_modules/" not in path
        and not path.endswith((".d.ts", ".min.js"))
    ]
    if source_files:
        source_roots = sorted(
            {
                PurePosixPath(path).parts[0]
                for path in source_files
                if len(PurePosixPath(path).parts) > 1
            }
        )
        surfaces.append(
            IntegrationSurface(
                kind=SurfaceKind.SOURCE,
                confidence=0.9 if "src" in source_roots else 0.8,
                evidence=(f"{len(source_files)} reusable source files",),
                detail={"source_files": source_files[:10], "roots": source_roots[:5]},
            )
        )

    surfaces.sort(key=lambda surface: (surface.priority, -surface.confidence))
    return surfaces


def best_surface(surfaces: Iterable[IntegrationSurface] | None) -> IntegrationSurface | None:
    candidates = list(surfaces or [])
    if not candidates:
        return None
    return min(candidates, key=lambda surface: (surface.priority, -surface.confidence))


def choose_integration(
    surfaces: Iterable[IntegrationSurface] | None, declared_strategy: str
) -> IntegrationChoice:
    """Choose the highest-priority viable surface and map it to a legal strategy."""
    declared = declared_strategy if declared_strategy in LEGAL_STRATEGIES else EXTRACT_STRATEGY
    candidates = list(surfaces or ())
    surface = best_surface(candidates)
    if surface is None:
        return IntegrationChoice(
            kind=None,
            mode="none",
            strategy=GENERATE_STRATEGY if declared == GENERATE_STRATEGY else declared,
            priority=len(COMPOSITION_PRIORITY) + 1,
            rationale=(
                "No hosted API, package, SDK, service or reusable source was found; "
                "generate only the missing functionality."
            ),
        )

    detail = dict(surface.detail)
    if surface.kind is SurfaceKind.HOSTED_API:
        base_urls = detail.get("base_urls") or []
        endpoint = str(base_urls[0]) if base_urls else "its documented contract"
        return IntegrationChoice(
            kind=surface.kind,
            mode="hosted_api",
            strategy=ADAPT_STRATEGY,
            priority=surface.priority,
            rationale=(
                f"Consume the existing hosted API at {endpoint} through a generated, typed "
                "HTTP client instead of copying upstream implementation."
            ),
            requires_credentials=True,
            detail=detail,
        )
    if surface.kind is SurfaceKind.SDK:
        package = str(detail.get("package") or "the upstream SDK")
        return IntegrationChoice(
            kind=surface.kind,
            mode="sdk",
            strategy=PACKAGE_STRATEGY,
            priority=surface.priority,
            rationale=f"Install the upstream SDK ({package}) and wire a canonical adapter.",
            detail=detail,
        )
    if surface.kind is SurfaceKind.PACKAGE:
        package = str(detail.get("package") or "the upstream package")
        return IntegrationChoice(
            kind=surface.kind,
            mode="package",
            strategy=PACKAGE_STRATEGY,
            priority=surface.priority,
            rationale=f"Install the upstream package ({package}) and wire a canonical adapter.",
            detail=detail,
        )
    if surface.kind is SurfaceKind.SERVICE:
        return IntegrationChoice(
            kind=surface.kind,
            mode="service",
            strategy=ADAPT_STRATEGY,
            priority=surface.priority,
            rationale=(
                "Deploy the upstream service independently and integrate it through its "
                "documented contract rather than rewriting it."
            ),
            requires_credentials=True,
            deployable=True,
            detail=detail,
        )
    return IntegrationChoice(
        kind=surface.kind,
        mode="source",
        strategy=EXTRACT_STRATEGY,
        priority=surface.priority,
        rationale=(
            "Reuse upstream source through closure extraction with full attribution; "
            "no API, package, SDK or deployable service is available."
        ),
        detail=detail,
    )


def surface_score(surfaces: Iterable[IntegrationSurface] | None) -> float:
    """1.0 for a hosted API down to 0.2 when nothing reusable was found."""
    surface = best_surface(surfaces)
    if surface is None:
        return 0.2
    return round(
        {
            SurfaceKind.HOSTED_API: 1.0,
            SurfaceKind.SDK: 0.95,
            SurfaceKind.PACKAGE: 0.9,
            SurfaceKind.SERVICE: 0.8,
            SurfaceKind.SOURCE: 0.72,
        }[surface.kind]
        * (0.85 + 0.15 * surface.confidence),
        4,
    )


def composition_fit(declared_strategy: str, choice: IntegrationChoice | None) -> float:
    """Fit of the evaluated surface to the declared tier, ranked by reuse priority.

    A surface that is at least as reusable as the declared tier always scores
    at least as high as the declared tier itself; otherwise a package surface
    would lose to source extraction simply because the blueprint happened to
    declare ``extract``.
    """
    if choice is None or choice.kind is None:
        return 0.2 if declared_strategy == GENERATE_STRATEGY else 0.1
    declared = declared_strategy if declared_strategy in LEGAL_STRATEGIES else EXTRACT_STRATEGY
    declared_priority = {
        PACKAGE_STRATEGY: 2,
        EXTRACT_STRATEGY: 4,
        ADAPT_STRATEGY: 5,
        GENERATE_STRATEGY: 6,
    }[declared]
    if choice.priority <= declared_priority:
        return 1.0
    return max(0.2, 1.0 - 0.15 * (choice.priority - declared_priority))


def declared_strategy_satisfied(
    declared_strategy: str, surfaces: Iterable[IntegrationSurface] | None
) -> tuple[bool, str]:
    """Whether the evidence supports the declared strategy for this module."""
    surface_kinds = {surface.kind for surface in (surfaces or ())}
    if declared_strategy == PACKAGE_STRATEGY:
        if surface_kinds & {SurfaceKind.HOSTED_API, SurfaceKind.SDK, SurfaceKind.PACKAGE}:
            return True, ""
        return (
            False,
            "package composition requires an installable package, SDK or hosted API, "
            "but none was found",
        )
    if declared_strategy == EXTRACT_STRATEGY and not surface_kinds:
        # Source extraction is the declared tier, but any evidence-backed reuse
        # surface (API, package, service) is stronger and must stay eligible.
        return (
            False,
            "source extraction requires a reusable surface (API, package, service or source), "
            "but none was found",
        )
    return True, ""


def summarize_surfaces(surfaces: Iterable[IntegrationSurface] | None) -> dict[str, Any]:
    ordered = sorted(surfaces or [], key=lambda surface: surface.priority)
    return {
        "best": ordered[0].as_dict() if ordered else None,
        "available": [surface.kind.value for surface in ordered],
        "count": len(ordered),
    }
