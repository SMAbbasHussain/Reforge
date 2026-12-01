"""Repository analysis and indexing (docs 9.3, 9.4, 8.2).

Deterministic facts (languages, manifests, dependencies, licenses, symbols,
entry points, secret findings) are computed from the snapshot. The model only
adds a capability summary, and every claim carries a confidence and evidence
reference so nothing inferred is presented as verified fact.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

from reforge_observability import get_logger
from reforge_provenance import LicenseStatus, license_status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from reforge_api.discovery.surfaces import detect_surfaces, summarize_surfaces
from reforge_api.domain.models import (
    DependencyRecord,
    DocumentChunk,
    Project,
    Repository,
    RepositoryAnalysis,
    RepositorySnapshot,
)
from reforge_api.events.bus import publish
from reforge_api.events.types import EventType
from reforge_api.intelligence.indexing import (
    collect_env_vars,
    detect_entry_points,
    detect_license,
    enumerate_source_files,
    parse_manifest,
)
from reforge_api.intelligence.snapshots import read_snapshot_files
from reforge_api.providers.llm.base import LLMProvider, LLMProviderError
from reforge_api.settings import get_settings
from reforge_api.shared.ids import new_id

log = get_logger(__name__)

ANALYZER_VERSION = "1.0"
ANALYSIS_SCHEMA_VERSION = "1.0"
MAX_CHUNKS = 400
MAX_EMBEDDED_CHUNKS = 32
SECRET_PATTERNS = ("AKIA", "ghp_", "sk-", "PRIVATE KEY")


async def latest_analysis(db: AsyncSession, snapshot_id: str) -> RepositoryAnalysis | None:
    statement = (
        select(RepositoryAnalysis)
        .where(
            RepositoryAnalysis.snapshot_id == snapshot_id,
            RepositoryAnalysis.analyzer_version == ANALYZER_VERSION,
        )
        .order_by(RepositoryAnalysis.created_at.desc())
    )
    return (await db.execute(statement)).scalars().first()


async def analyze_snapshot(
    db: AsyncSession,
    *,
    project: Project,
    repository: Repository,
    snapshot: RepositorySnapshot,
    llm: LLMProvider,
    force: bool = False,
) -> RepositoryAnalysis:
    if not force:
        existing = await latest_analysis(db, snapshot.id)
        if existing is not None:
            return existing

    settings = get_settings()
    files = await read_snapshot_files(snapshot)
    sources = enumerate_source_files(files, max_files=settings.discovery_max_files_per_candidate * 4)

    languages = sorted({source.language for source in sources if source.language != "unknown"})
    manifests: dict[str, Any] = {}
    package_manifests: dict[str, Any] = {}
    dependencies: list[dict[str, Any]] = []
    build_commands: list[str] = []
    test_commands: list[str] = []
    for path in files:
        name = path.rsplit("/", 1)[-1]
        if name not in {"package.json", "pyproject.toml", "requirements.txt"}:
            continue
        text = files[path].decode("utf-8", errors="replace")
        if name == "package.json":
            try:
                parsed_document = json.loads(text)
                package_manifests[path] = parsed_document if isinstance(parsed_document, dict) else {}
            except json.JSONDecodeError:
                package_manifests[path] = {}
        parsed = parse_manifest(path, text)
        if not parsed:
            continue
        manifests[path] = parsed
        parsed_build = parsed.get("build_commands")
        parsed_tests = parsed.get("test_commands")
        if isinstance(parsed_build, list):
            build_commands.extend(str(command) for command in parsed_build)
        if isinstance(parsed_tests, list):
            test_commands.extend(str(command) for command in parsed_tests)
        for key, kind in (("dependencies", "runtime"), ("dev_dependencies", "test")):
            declared = parsed.get(key)
            if not isinstance(declared, dict):
                continue
            for name_value, version in declared.items():
                dependencies.append(
                    {
                        "name": str(name_value),
                        "version_range": str(version),
                        "kind": kind,
                        "origin": path,
                    }
                )
        if parsed.get("kind") == "python":
            requirements = parsed.get("dependencies")
            for requirement in requirements if isinstance(requirements, list) else []:
                dependencies.append(
                    {
                        "name": str(requirement),
                        "version_range": "*",
                        "kind": "runtime",
                        "origin": path,
                    }
                )

    frameworks = sorted(
        {
            framework
            for framework in ("next", "react", "express", "fastapi", "django", "vue", "svelte")
            if any(framework in dependency["name"].lower() for dependency in dependencies)
        }
    )
    license_findings = detect_license(files)
    entry_points = detect_entry_points(sources)
    env_vars = collect_env_vars(sources)
    readme_candidates = sorted(
        (path for path in files if path.rsplit("/", 1)[-1].lower() == "readme.md"),
        key=lambda path: path.count("/"),
    )
    readme_text = (
        files[readme_candidates[0]].decode("utf-8", errors="replace")
        if readme_candidates
        else ""
    )
    primary_manifest: dict[str, Any] = package_manifests.get("package.json") or next(
        iter(package_manifests.values()), {}
    )
    surfaces = detect_surfaces(
        package_json=primary_manifest,
        tree_paths=files,
        readme_text=readme_text,
        description=repository.description,
        topics=list((repository.metadata_json or {}).get("topics") or []),
    )
    surface_summary = summarize_surfaces(surfaces)
    security_findings: list[dict[str, Any]] = []
    for source in sources:
        for pattern in SECRET_PATTERNS:
            if pattern in source.text:
                security_findings.append(
                    {"kind": "possible_secret", "path": source.path, "pattern": pattern}
                )

    evidence = "\n".join(
        f"- {source.path} ({source.language}): {', '.join(source.symbols[:6])}"
        for source in sources[:60]
    )
    summary = ""
    capabilities: list[str] = []
    confidence = 0.6
    model_version = getattr(llm, "model", getattr(llm, "name", "unknown"))
    try:
        payload = await asyncio.wait_for(
            llm.complete_json(
                task="analysis",
                system=(
                    "Summarise the repository architecture and capabilities strictly from the file "
                    "evidence provided. Do not invent behaviour."
                ),
                user=(
                    f"Repository: {repository.owner}/{repository.name}\n"
                    f"License: {license_findings.get('spdx')}\n"
                    f"Detected reuse surfaces: {json.dumps(surface_summary)}\n"
                    f"Files:\n{evidence}"
                ),
                schema_hint={"architecture_summary": "string", "capabilities": ["string"]},
            ),
            timeout=15.0,
        )
        summary = str(payload.get("architecture_summary") or "")
        capabilities = [str(value) for value in payload.get("capabilities") or []][:20]
        confidence = float(payload.get("confidence") or 0.5)
    except (TimeoutError, LLMProviderError, ValueError, TypeError) as exc:
        log.warning("analysis_llm_failed", error=str(exc) or type(exc).__name__)
        summary = (
            f"Deterministic analysis of {len(sources)} source files in "
            f"{', '.join(languages) or 'unknown'} languages."
        )
        capabilities = sorted({symbol for source in sources for symbol in source.symbols})[:20]
        confidence = 0.55

    spdx = license_findings.get("spdx")
    status = license_status(str(spdx) if spdx else None)
    if status is LicenseStatus.DENIED:
        security_findings.append({"kind": "license_policy", "license": spdx})

    analysis = RepositoryAnalysis(
        id=new_id("ana"),
        snapshot_id=snapshot.id,
        analyzer_version=ANALYZER_VERSION,
        model_provider=getattr(llm, "name", "fake"),
        model_version=str(model_version),
        analysis_schema_version=ANALYSIS_SCHEMA_VERSION,
        languages=languages,
        frameworks=frameworks,
        architecture_summary=summary,
        capabilities=capabilities,
        entry_points=entry_points,
        public_interfaces=sorted({symbol for source in sources for symbol in source.symbols})[:60],
        dependencies=dependencies,
        build_commands=sorted(set(build_commands)),
        test_commands=sorted(set(test_commands)),
        security_findings=security_findings,
        license_findings={**license_findings, "status": status.value, "env_vars": env_vars},
        integration_surfaces=[surface.as_dict() for surface in surfaces],
        confidence=confidence,
    )
    db.add(analysis)
    await db.flush()

    for dependency in dependencies:
        db.add(
            DependencyRecord(
                id=new_id("dr"),
                analysis_id=analysis.id,
                name=dependency["name"],
                version_range=dependency["version_range"],
                kind=dependency["kind"],
                origin_module=None,
                license=None,
            )
        )

    await _index_chunks(db, analysis=analysis, snapshot=snapshot, sources=sources, llm=llm)
    await publish(
        db,
        project_id=project.id,
        event_type=EventType.REPOSITORY_ANALYSIS_COMPLETED,
        payload={
            "repository": repository.canonical_url,
            "snapshot_id": snapshot.id,
            "analysis_id": analysis.id,
            "languages": languages,
            "license": spdx,
            "best_surface": (surface_summary.get("best") or {}).get("kind"),
        },
    )
    log.info("repository_analyzed", repository=repository.canonical_url, files=len(sources))
    return analysis


async def _index_chunks(
    db: AsyncSession,
    *,
    analysis: RepositoryAnalysis,
    snapshot: RepositorySnapshot,
    sources: list[Any],
    llm: LLMProvider,
) -> None:
    selected = sources[:MAX_CHUNKS]
    texts = [
        f"{source.path}\n{' '.join(source.symbols[:20])}\n{source.text[:2000]}" for source in selected
    ]
    embeddings: list[list[float]] = []
    if selected:
        try:
            batches = [
                texts[start : start + 16]
                for start in range(0, min(len(texts), MAX_EMBEDDED_CHUNKS), 16)
            ]
            results = await asyncio.wait_for(
                asyncio.gather(*(llm.embed(batch) for batch in batches)),
                timeout=15.0,
            )
            for chunk_vectors in results:
                embeddings.extend(chunk_vectors)
        except Exception as exc:
            log.warning("embedding_failed", error=str(exc) or type(exc).__name__)
            embeddings = []

    for index, source in enumerate(selected):
        vector = embeddings[index] if index < len(embeddings) else []
        db.add(
            DocumentChunk(
                id=new_id("chk"),
                snapshot_id=snapshot.id,
                analysis_id=analysis.id,
                path=source.path,
                language=source.language,
                symbol=source.symbols[0] if source.symbols else None,
                content=source.text[:8000],
                search_text=(
                    f"{source.path} {' '.join(source.symbols[:20])} "
                    f"{' '.join(source.imports[:20])} {source.text[:2000]}"
                ),
                embedding=vector,
            )
        )
    await db.flush()
