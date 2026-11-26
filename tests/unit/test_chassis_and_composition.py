"""Target chassis and four-tier composition gate (ADRs 0004, 0005)."""

from __future__ import annotations

from pathlib import Path

import pytest
from reforge_api.compatibility.chassis import (
    chassis_alignment_score,
    detect_chassis_conflicts,
)
from reforge_api.extraction.composition import compose_module
from reforge_api.security.policies import build_mode
from reforge_blueprint_schema import TargetChassis, validate_blueprint
from reforge_blueprint_schema.validation import BlueprintValidationError

from tests.support import blueprint_document, module


def test_clean_packages_align_with_the_golden_stack():
    assert detect_chassis_conflicts(["next", "react", "drizzle-orm", "zod", "tailwindcss"]) == []
    assert chassis_alignment_score(["next", "react", "drizzle-orm"]) == 1.0


def test_competing_orm_http_and_css_frameworks_are_rejected():
    conflicts = detect_chassis_conflicts(
        ["prisma", "@prisma/client", "express", "styled-components", "yup"]
    )
    kinds = {conflict.kind for conflict in conflicts}
    packages = {conflict.package for conflict in conflicts}
    assert kinds == {"orm", "http", "css", "validation"}
    assert {"prisma", "express", "styled-components", "yup"} <= packages
    assert all(conflict.requires_approval for conflict in conflicts)
    assert chassis_alignment_score(["prisma", "express", "styled-components", "yup"]) == 0.0


def test_custom_chassis_changes_the_boundary():
    chassis = TargetChassis(
        framework="nextjs-app-router",
        allowed_http_frameworks=["nextjs-app-router", "fastify"],
    )
    assert detect_chassis_conflicts(["fastify"], chassis) == []


def test_blueprint_rejects_package_module_without_dependencies():
    document = blueprint_document(
        modules=[
            module(
                "queue",
                "Queue",
                composition_strategy="package",
                package_dependencies=[],
            )
        ],
        dependencies=[],
    )
    with pytest.raises(Exception) as excinfo:
        validate_blueprint(document)
    assert "package_dependencies" in str(excinfo.value)


def test_blueprint_requires_target_license_and_chassis_coherence():
    document = blueprint_document()
    document.pop("target_license")
    with pytest.raises(BlueprintValidationError):
        validate_blueprint(document)

    document = blueprint_document()
    document["target_chassis"]["orm"] = "prisma"
    with pytest.raises(Exception) as excinfo:
        validate_blueprint(document)
    assert "allowed_orms" in str(excinfo.value)


def test_package_strategy_writes_typed_glue_and_records_generated_provenance(tmp_path: Path):
    document = blueprint_document(
        modules=[
            module(
                "job-queue",
                "Job Queue",
                composition_strategy="package",
                package_dependencies=["bullmq"],
            )
        ],
        dependencies=[],
    )
    blueprint = validate_blueprint(document)
    with build_mode():
        result = compose_module(module=blueprint.modules[0], destination_root=tmp_path)
    source = (tmp_path / result.files[0]).read_text(encoding="utf-8")
    assert "packages = [" in source
    assert "bullmq" in source
    assert "createJobQueueAdapter" in source
    assert result.generated_files[0].composition_strategy == "package"
    assert result.transformations[0].transformation_type == "generate"


def test_adapt_pattern_and_generate_produce_runnable_native_modules(tmp_path: Path):
    document = blueprint_document(
        modules=[
            module("dashboard", "Dashboard", composition_strategy="adapt_pattern"),
            module("search", "Search", composition_strategy="generate"),
        ],
        dependencies=[],
    )
    blueprint = validate_blueprint(document)
    with build_mode():
        first = compose_module(
            module=blueprint.modules[0],
            destination_root=tmp_path,
            upstream_reference="https://example.invalid/upstream-dashboard",
        )
        second = compose_module(module=blueprint.modules[1], destination_root=tmp_path)
    first_source = (tmp_path / first.files[0]).read_text(encoding="utf-8")
    second_source = (tmp_path / second.files[0]).read_text(encoding="utf-8")
    assert "adapt_pattern" in first_source
    assert "upstream-dashboard" in first_source
    assert "createDashboardService" in first_source
    assert "generate" in second_source
    assert "createSearchService" in second_source
