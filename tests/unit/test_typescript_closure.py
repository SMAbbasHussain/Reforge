"""Compiler-native TypeScript analysis gate (ADR 0006)."""

from __future__ import annotations

from pathlib import Path

import pytest
from reforge_api.extraction.closure import plan_extraction, resolve_import, tsconfig_aliases
from reforge_api.extraction.typescript import (
    analyze_typescript_closure,
    node_available,
)

FIXTURES = Path("tests/fixtures/repos")


def fixture_texts(name: str) -> dict[str, str]:
    root = FIXTURES / name
    return {
        path.relative_to(root).as_posix(): path.read_text(encoding="utf-8")
        for path in root.rglob("*")
        if path.is_file()
    }


def test_tsconfig_alias_resolution_handles_glob_patterns():
    aliases = tsconfig_aliases(fixture_texts("fixture-auth-module"))
    assert aliases == {"@auth/*": ["src/*"]}
    known = {"src/index.ts", "src/session.ts", "src/types.ts"}
    assert resolve_import("@auth/session", "src/index.ts", known, aliases) == "src/session.ts"


@pytest.mark.skipif(not node_available(), reason="node is required for the compiler API")
def test_compiler_closure_resolves_aliases_barrels_and_type_only_imports():
    result = analyze_typescript_closure(
        FIXTURES / "fixture-auth-module", ["src/index.ts"]
    )
    assert result.ok, result.error
    assert result.engine == "typescript"
    assert set(result.files) >= {"src/index.ts", "src/session.ts", "src/types.ts", "src/barrel/index.ts"}
    assert result.external_packages == []
    assert result.unresolved == []
    assert "src/types.ts" in result.type_only_imports


@pytest.mark.skipif(not node_available(), reason="node is required for the compiler API")
def test_compiler_closure_survives_nested_internal_imports():
    result = analyze_typescript_closure(FIXTURES / "nested-deps", ["src/index.ts"])
    assert result.ok, result.error
    assert "src/shared/util.ts" in result.files
    assert all(not package.startswith("@") for package in result.external_packages)


def test_lexical_fallback_keeps_alias_and_barrel_closure():
    texts = fixture_texts("fixture-auth-module")
    plan = plan_extraction(
        module_id="authentication",
        texts=texts,
        entry_points=["src/index.ts"],
        license_spdx="MIT",
        target_license="MIT",
        composition_strategy="extract",
        semantic=None,
    )
    assert plan.resolution_engine == "lexical"
    assert set(plan.files) >= {"src/index.ts", "src/session.ts", "src/types.ts", "src/barrel/index.ts"}
    assert plan.external_packages == []
