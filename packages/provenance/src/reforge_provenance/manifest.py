"""Build manifests, transformation records and source attribution (docs 11.5, 24)."""

from __future__ import annotations

from datetime import UTC, datetime

from pydantic import BaseModel, ConfigDict, Field

MANIFEST_VERSION = "1.1"


def _now() -> datetime:
    return datetime.now(UTC)


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SourceProvenance(_Model):
    repository: str
    commit_sha: str
    license: str | None = None
    extracted_paths: list[str] = Field(default_factory=list)


class FileProvenance(_Model):
    repository: str
    commit_sha: str
    original_path: str
    destination_path: str
    original_digest: str
    result_digest: str
    license_spdx: str | None = None


class TransformationRecord(_Model):
    repository: str
    commit_sha: str
    original_path: str
    destination_path: str
    original_digest: str
    result_digest: str
    transformation_type: str = "copy"
    reason: str = ""
    agent: str = "extraction-agent"
    timestamp: datetime = Field(default_factory=_now)


class AttributionRecord(_Model):
    repository: str
    commit_sha: str
    license: str | None
    files: list[str] = Field(default_factory=list)
    notice_text: str = ""


class ToolVersions(_Model):
    reforge_version: str = "0.1.0"
    analyzer_version: str = "2.0"
    integration_agent_version: str = "2.0"
    extraction_agent_version: str = "2.0"


class ValidationSummary(_Model):
    build_passed: bool = False
    unit_tests_passed: bool = False
    integration_tests_passed: bool = False
    end_to_end_passed: bool = False
    details: dict[str, str] = Field(default_factory=dict)


class GeneratedFile(_Model):
    """Native code written by Reforge rather than copied from upstream."""

    path: str
    digest: str
    composition_strategy: str
    module_id: str
    reason: str = ""
    upstream_reference: str | None = None


class IntegrationProvenance(_Model):
    """An upstream component reused through a package, API or service contract."""

    module_id: str
    repository: str
    mode: str
    priority: int = 6
    license: str | None = None
    dependency: dict[str, str] = Field(default_factory=dict)
    base_url: str | None = None
    env_vars: list[str] = Field(default_factory=list)
    service: dict[str, str] = Field(default_factory=dict)
    glue_files: list[str] = Field(default_factory=list)
    reason: str = ""
    notice_text: str = ""


class CompositionMetrics(_Model):
    """Evaluation metrics from docs 26.

    ``glue_to_extracted_ratio`` is ``extracted_lines / total_lines`` exactly as
    specified by the product metric; ``generated_glue_lines`` is reported
    separately so the ratio can be read either way.
    """

    extracted_lines: int = 0
    generated_glue_lines: int = 0
    total_lines: int = 0
    extracted_to_total_ratio: float = 0.0
    glue_to_extracted_ratio: float = 0.0
    build_passed: bool = False
    composition_strategies: dict[str, int] = Field(default_factory=dict)


def composition_metrics(
    *,
    extracted_lines: int,
    generated_glue_lines: int,
    total_lines: int,
    build_passed: bool = False,
    composition_strategies: dict[str, int] | None = None,
) -> CompositionMetrics:
    total = max(total_lines, extracted_lines + generated_glue_lines, 1)
    return CompositionMetrics(
        extracted_lines=extracted_lines,
        generated_glue_lines=generated_glue_lines,
        total_lines=total_lines or total,
        extracted_to_total_ratio=round(extracted_lines / total, 4),
        glue_to_extracted_ratio=round(extracted_lines / total, 4),
        build_passed=build_passed,
        composition_strategies=composition_strategies or {},
    )


class BuildManifest(_Model):
    manifest_version: str = MANIFEST_VERSION
    project_id: str
    build_id: str
    blueprint_version: int
    target: dict[str, str] = Field(default_factory=dict)
    sources: list[SourceProvenance] = Field(default_factory=list)
    files: list[FileProvenance] = Field(default_factory=list)
    transformations: list[TransformationRecord] = Field(default_factory=list)
    generated_files: list[GeneratedFile] = Field(default_factory=list)
    attributions: list[AttributionRecord] = Field(default_factory=list)
    integrations: list[IntegrationProvenance] = Field(default_factory=list)
    module_composition: dict[str, str] = Field(default_factory=dict)
    composition: CompositionMetrics = Field(default_factory=CompositionMetrics)
    tools: ToolVersions = Field(default_factory=ToolVersions)
    validation: ValidationSummary = Field(default_factory=ValidationSummary)
    dependency_lock_hashes: dict[str, str] = Field(default_factory=dict)
    configuration_hash: str = ""
    created_at: datetime = Field(default_factory=_now)


def build_manifest(
    *,
    project_id: str,
    build_id: str,
    blueprint_version: int,
    target: dict[str, str] | None = None,
    files: list[FileProvenance] | None = None,
    transformations: list[TransformationRecord] | None = None,
    generated_files: list[GeneratedFile] | None = None,
    module_composition: dict[str, str] | None = None,
    composition: CompositionMetrics | None = None,
    validation: ValidationSummary | None = None,
    dependency_lock_hashes: dict[str, str] | None = None,
    configuration_hash: str = "",
    integrations: list[IntegrationProvenance] | None = None,
) -> BuildManifest:
    files = files or []
    transformations = transformations or []
    generated_files = generated_files or []
    grouped: dict[tuple[str, str, str | None], SourceProvenance] = {}
    attributions: list[AttributionRecord] = []
    for record in files:
        key = (record.repository, record.commit_sha, record.license_spdx)
        source = grouped.setdefault(
            key,
            SourceProvenance(
                repository=record.repository,
                commit_sha=record.commit_sha,
                license=record.license_spdx,
            ),
        )
        source.extracted_paths.append(record.original_path)

    by_repo: dict[tuple[str, str, str | None], list[str]] = {}
    for record in files:
        by_repo.setdefault((record.repository, record.commit_sha, record.license_spdx), []).append(
            record.original_path
        )
    for (repository, commit, spdx), paths in sorted(by_repo.items()):
        attributions.append(
            AttributionRecord(
                repository=repository,
                commit_sha=commit,
                license=spdx,
                files=sorted(paths),
                notice_text=f"{repository} @ {commit} ({spdx or 'license unknown'})",
            )
        )

    return BuildManifest(
        project_id=project_id,
        build_id=build_id,
        blueprint_version=blueprint_version,
        target=target or {},
        sources=sorted(grouped.values(), key=lambda source: source.repository),
        files=files,
        transformations=transformations,
        generated_files=generated_files,
        attributions=attributions,
        integrations=integrations or [],
        module_composition=module_composition or {},
        composition=composition or CompositionMetrics(),
        validation=validation or ValidationSummary(),
        dependency_lock_hashes=dependency_lock_hashes or {},
        configuration_hash=configuration_hash,
    )


def render_third_party_notices(manifest: BuildManifest) -> str:
    """Generate THIRD_PARTY_NOTICES.md content; never strip attribution headers."""
    lines = ["# Third-party notices", ""]
    lines.append(
        "This project contains source code extracted from the following repositories. "
        "Original copyright and license notices are preserved with the extracted files."
    )
    lines.append("")
    for attribution in manifest.attributions:
        lines.append(f"## {attribution.repository}")
        lines.append("")
        lines.append(f"- Commit: `{attribution.commit_sha}`")
        lines.append(f"- License: {attribution.license or 'not declared'}")
        lines.append("- Extracted files:")
        for path in attribution.files:
            lines.append(f"  - `{path}`")
        lines.append("")
    if len(lines) == 3:
        lines.append("No third-party source was extracted.")
    if manifest.integrations:
        lines.append("")
        lines.append("## Integrated upstream components")
        lines.append("")
        lines.append(
            "These modules reuse upstream behaviour through a package, HTTP API or "
            "deployable service contract. Only thin adapters and configuration were generated."
        )
        lines.append("")
        for integration in sorted(manifest.integrations, key=lambda item: item.module_id):
            lines.append(f"### {integration.module_id} ({integration.mode})")
            lines.append("")
            lines.append(f"- Repository: {integration.repository or 'not recorded'}")
            lines.append(f"- License: {integration.license or 'not declared'}")
            lines.append(f"- Reuse priority: {integration.priority}")
            if integration.dependency:
                lines.append(
                    "- Dependency: "
                    f"{integration.dependency.get('name', '')}@"
                    f"{integration.dependency.get('version', 'latest')}"
                )
            if integration.base_url:
                lines.append(f"- Base URL: {integration.base_url}")
            if integration.service:
                lines.append(
                    "- Service: "
                    f"{integration.service.get('upstream_url', integration.repository)} "
                    f"(health: {integration.service.get('health_path', '/health')})"
                )
            if integration.env_vars:
                lines.append(f"- Environment: {', '.join(integration.env_vars)}")
            if integration.glue_files:
                lines.append(f"- Generated glue: {', '.join(integration.glue_files)}")
            lines.append("")
    return "\n".join(lines) + "\n"
