"""Phase 5/6 gate: extraction closure, provenance and compatibility."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from reforge_api.compatibility.dependencies import (
    DependencyEdge,
    detect_conflicts,
    merged_dependencies,
)
from reforge_api.compatibility.integration import write_adapters
from reforge_api.extraction.closure import plan_extraction, resolve_import
from reforge_api.extraction.copy import LicensePolicyViolation, extract_module
from reforge_blueprint_schema import validate_blueprint
from reforge_provenance import sha256_text

from tests.support import blueprint_document

FIXTURES = Path(__file__).parent.parent / "fixtures" / "repos"


def read_repo(name: str) -> dict[str, str]:
    root = FIXTURES / name
    return {
        path.relative_to(root).as_posix(): path.read_text(encoding="utf-8")
        for path in root.rglob("*")
        if path.is_file() and path.name != ".reforge.json"
    }


def test_relative_import_resolution_handles_extensions_and_index_files():
    known = {"src/index.ts": "typescript", "src/components/Button.ts": "typescript"}
    assert resolve_import("./components/Button.js", "src/index.ts", known) == "src/components/Button.ts"
    assert resolve_import("./components/Button", "src/index.ts", known) == "src/components/Button.ts"
    assert resolve_import("./missing", "src/index.ts", known) is None


def test_closure_walks_nested_internal_dependencies():
    texts = read_repo("nested-deps")
    plan = plan_extraction(
        module_id="frontend",
        texts=texts,
        entry_points=["src/index.ts"],
        license_spdx="MIT",
    )
    assert set(plan.files) == {
        "src/index.ts",
        "src/components/Button.ts",
        "src/shared/util.ts",
    }
    assert plan.strategy == "symbol"
    assert plan.external_packages == []
    assert not plan.requires_approval


def test_closure_collects_external_packages_and_env_vars():
    texts = {
        "src/index.ts": (
            "import express from 'express';\n"
            "import { z } from 'zod/v4';\n"
            "const key = process.env.SERVICE_KEY;\n"
            "export const app = express();\n"
        )
    }
    plan = plan_extraction(
        module_id="api", texts=texts, entry_points=["src/index.ts"], license_spdx="Apache-2.0"
    )
    assert plan.external_packages == ["express", "zod"]
    assert plan.env_vars == ["SERVICE_KEY"]


def test_unknown_license_requires_approval(tmp_path):
    texts = read_repo("no-license-module")
    plan = plan_extraction(
        module_id="notifications",
        texts=texts,
        entry_points=["src/index.ts"],
        license_spdx=None,
    )
    assert plan.requires_approval
    with pytest.raises(LicensePolicyViolation):
        extract_module(
            plan=plan,
            texts=texts,
            destination_root=tmp_path,
            repository="fixtures/notification-service",
            commit_sha="a" * 40,
            license_spdx=None,
        )
    assert not (tmp_path / "src").exists()


def test_extraction_records_provenance_and_preserves_license(tmp_path):
    texts = read_repo("auth-module")
    plan = plan_extraction(
        module_id="authentication",
        texts=texts,
        entry_points=["src/index.ts"],
        license_spdx="MIT",
    )
    result = extract_module(
        plan=plan,
        texts=texts,
        destination_root=tmp_path,
        repository="fixtures/auth-module",
        commit_sha="b" * 40,
        license_spdx="MIT",
    )
    assert set(result.files) == {"src/index.ts", "src/session.ts"}
    assert (tmp_path / "src" / "modules" / "authentication" / "src" / "index.ts").exists()
    assert (tmp_path / "third_party" / "authentication" / "LICENSE").exists()

    record = result.file_provenance[0]
    assert record.repository == "fixtures/auth-module"
    assert record.commit_sha == "b" * 40
    assert record.original_digest == record.result_digest == sha256_text(texts[record.original_path])
    assert all(transform.transformation_type == "copy" for transform in result.transformations)


def test_unsupported_language_is_deferred(tmp_path):
    texts = {"src/index.ts": "export const a = 1;\n", "scripts/tool.py": "print('hi')\n"}
    plan = plan_extraction(
        module_id="core", texts=texts, entry_points=["src/index.ts"], license_spdx="MIT"
    )
    assert plan.files == ["src/index.ts"]


def test_dependency_conflicts_are_detected_and_excluded():
    edges = [
        DependencyEdge("react", "^17.0.0", "runtime", "frontend"),
        DependencyEdge("react", "^18.0.0", "runtime", "messaging"),
        DependencyEdge("lodash", "^4.17.0", "runtime", "authentication"),
        DependencyEdge("left-pad", "^1.0.0", "runtime", "notifications", license="GPL-3.0-only"),
    ]
    conflicts = detect_conflicts(edges)
    names = {(conflict.name, conflict.kind) for conflict in conflicts}
    assert ("react", "version") in names
    assert ("left-pad", "license") in names
    assert all(conflict.requires_approval for conflict in conflicts)
    merged = merged_dependencies(edges, conflicts)
    assert "react" not in merged
    assert "left-pad" not in merged
    assert merged["lodash"] == "^4.17.0"


def test_generated_contract_test_executes_under_node(tmp_path):
    """The adapter mapping is executed, not merely generated."""
    blueprint = validate_blueprint(blueprint_document())
    write_adapters(tmp_path, blueprint)
    test_files = [p.relative_to(tmp_path).as_posix() for p in sorted((tmp_path / "tests").glob("*.test.mjs"))]
    result = subprocess.run(
        ["node", "--test", *test_files],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "pass" in (result.stdout + result.stderr).lower()


def test_canonical_models_cover_every_adapter_import(tmp_path):
    """The typed adapters import ReforgeUser/ReforgeMessage whatever the blueprint lists."""
    from reforge_api.compatibility.contracts import write_contracts

    document = blueprint_document()
    document["architecture"]["data_models"] = ["User", "Session"]
    blueprint = validate_blueprint(document)
    write_contracts(tmp_path, blueprint)
    write_adapters(tmp_path, blueprint)

    models = (tmp_path / "src" / "contracts" / "models.ts").read_text(encoding="utf-8")
    assert "export interface ReforgeUser" in models
    assert "export interface ReforgeMessage" in models
    adapters = (tmp_path / "src" / "adapters" / "adapters.ts").read_text(encoding="utf-8")
    assert "import type { ReforgeMessage, ReforgeUser }" in adapters
