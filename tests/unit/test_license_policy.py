"""License policy engine gate: deterministic SPDX compatibility (ADR 0010)."""

from __future__ import annotations

import pytest
from reforge_provenance import (
    FileLicenseFinding,
    LicenseDecision,
    evaluate_license_policy,
)


def decision(target: str, candidates: list[str | None], strategy: str = "extract") -> LicenseDecision:
    return evaluate_license_policy(target, candidates, strategy)


@pytest.mark.parametrize("license_id", ["MIT", "Apache-2.0", "BSD-3-Clause", "ISC"])
def test_permissive_licenses_compose_without_approval(license_id: str):
    result = decision("MIT", [license_id])
    assert result.allowed
    assert not result.requires_approval
    assert result.conflicts == []


def test_proprietary_target_accepts_permissive_and_rejects_copyleft():
    assert decision("PROPRIETARY", ["MIT"]).allowed
    assert decision("PROPRIETARY", ["Apache-2.0"]).allowed
    for copyleft in ("GPL-3.0-only", "AGPL-3.0-only", "SSPL-1.0"):
        result = decision("PROPRIETARY", [copyleft])
        assert not result.allowed
        assert result.requires_approval
        assert result.conflicts


def test_lgpl_is_allowed_as_a_package_but_needs_approval_when_extracted():
    packaged = decision("PROPRIETARY", ["LGPL-3.0-only"], "package")
    extracted = decision("PROPRIETARY", ["LGPL-3.0-only"], "extract")
    assert packaged.allowed
    assert not packaged.requires_approval
    assert not extracted.allowed
    assert extracted.requires_approval


def test_gpl_is_incompatible_with_mit_extraction_but_compatible_with_gpl_target():
    incompatible = decision("MIT", ["GPL-3.0-only"], "extract")
    compatible = decision("GPL-3.0-only", ["GPL-3.0-only"], "extract")
    assert not incompatible.allowed
    assert incompatible.requires_approval
    assert compatible.allowed


def test_agpl_requires_an_agpl_target():
    assert decision("PROPRIETARY", ["AGPL-3.0-only"]).requires_approval
    assert decision("AGPL-3.0-only", ["AGPL-3.0-only"]).allowed
    assert not decision("MIT", ["AGPL-3.0-only"]).allowed


def test_apache_two_is_incompatible_with_gpl_two_only():
    result = decision("GPL-2.0-only", ["Apache-2.0"])
    assert not result.allowed
    assert any("Apache-2.0" in conflict.reason for conflict in result.conflicts)


@pytest.mark.parametrize("missing", [None, "", "NOASSERTION", "UNKNOWN", "Not-A-Real-License"])
def test_missing_or_unknown_candidate_license_is_default_deny(missing: str | None):
    result = decision("MIT", [missing])
    assert not result.allowed
    assert result.requires_approval
    assert result.conflicts


def test_missing_target_license_is_default_deny():
    result = decision("NOASSERTION", ["MIT"])
    assert not result.allowed
    assert result.requires_approval


def test_mixed_licenses_report_every_conflict():
    result = decision("MIT", ["MIT", "BSD-3-Clause", "GPL-3.0-only", "Apache-2.0"])
    assert not result.allowed
    assert len(result.conflicts) == 1
    assert result.conflicts[0].license == "GPL-3.0-only"


def test_file_level_findings_are_default_deny():
    result = evaluate_license_policy(
        "MIT",
        ["MIT"],
        "extract",
        file_findings=[
            FileLicenseFinding(path="src/unknown.ts", license=None, confidence=0.0),
            FileLicenseFinding(path="src/weak.ts", license="MIT", confidence=0.5),
        ],
    )
    assert not result.allowed
    assert {conflict.path for conflict in result.conflicts} == {"src/unknown.ts", "src/weak.ts"}


def test_unknown_composition_strategy_is_rejected():
    result = decision("MIT", ["MIT"], "copy-everything")
    assert not result.allowed
    assert result.requires_approval
