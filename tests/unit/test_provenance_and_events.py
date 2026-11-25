"""Phase 4/5 gate: licence policy, manifests and redaction."""

from __future__ import annotations

from reforge_api.events.sse import format_sse, parse_cursor
from reforge_observability import redact_mapping, redact_text
from reforge_provenance import (
    FileProvenance,
    LicenseStatus,
    TransformationRecord,
    build_manifest,
    detect_license_from_text,
    license_status,
    render_third_party_notices,
    sha256_tree_digest,
)


def test_license_policy_classification():
    assert license_status("MIT") is LicenseStatus.ALLOWED
    assert license_status("Apache-2.0") is LicenseStatus.ALLOWED
    assert license_status("MPL-2.0") is LicenseStatus.NEEDS_REVIEW
    assert license_status("GPL-3.0-only") is LicenseStatus.DENIED
    assert license_status(None) is LicenseStatus.UNKNOWN
    assert license_status("WTFPL-ish") is LicenseStatus.UNKNOWN


def test_metrics_registry_keeps_bounded_labelled_series():
    from reforge_observability import Metrics

    registry = Metrics()
    registry.increment("events.published", event_type="build.started")
    registry.increment("events.published", event_type="build.started")
    registry.observe("build.stage.duration_ms", 12.5, stage="unit_validation")
    registry.observe("build.stage.duration_ms", 7.5, stage="unit_validation")
    snapshot = registry.snapshot()
    assert snapshot["counters"]["events.published{event_type=build.started}"] == 2
    timing = snapshot["timings"]["build.stage.duration_ms{stage=unit_validation}"]
    assert timing["count"] == 2
    assert timing["avg_ms"] == 10.0
    assert timing["max_ms"] == 12.5


def test_detect_license_from_text_covers_common_files():
    assert detect_license_from_text("Permission is hereby granted, free of charge") == "MIT"
    assert detect_license_from_text("Apache License Version 2.0") == "Apache-2.0"
    assert detect_license_from_text("GNU AFFERO GENERAL PUBLIC LICENSE") == "AGPL-3.0-only"
    assert detect_license_from_text("proprietary internal code") is None


def test_manifest_groups_provenance_and_renders_notices():
    files = [
        FileProvenance(
            repository="fixtures/auth-module",
            commit_sha="a" * 40,
            original_path="src/index.ts",
            destination_path="src/modules/authentication/src/index.ts",
            original_digest="1",
            result_digest="1",
            license_spdx="MIT",
        ),
        FileProvenance(
            repository="fixtures/auth-module",
            commit_sha="a" * 40,
            original_path="src/session.ts",
            destination_path="src/modules/authentication/src/session.ts",
            original_digest="2",
            result_digest="2",
            license_spdx="MIT",
        ),
        FileProvenance(
            repository="fixtures/messaging-module",
            commit_sha="b" * 40,
            original_path="src/index.ts",
            destination_path="src/modules/messaging/src/index.ts",
            original_digest="3",
            result_digest="3",
            license_spdx="Apache-2.0",
        ),
    ]
    transformations = [
        TransformationRecord(
            repository=record.repository,
            commit_sha=record.commit_sha,
            original_path=record.original_path,
            destination_path=record.destination_path,
            original_digest=record.original_digest,
            result_digest=record.result_digest,
        )
        for record in files
    ]
    manifest = build_manifest(
        project_id="prj_1",
        build_id="bld_1",
        blueprint_version=2,
        files=files,
        transformations=transformations,
    )
    assert len(manifest.sources) == 2
    assert {source.repository for source in manifest.sources} == {
        "fixtures/auth-module",
        "fixtures/messaging-module",
    }
    notices = render_third_party_notices(manifest)
    assert "fixtures/auth-module" in notices
    assert "MIT" in notices
    assert "src/session.ts" in notices


def test_tree_digest_is_order_independent():
    pairs = [("a", "1"), ("b", "2")]
    assert sha256_tree_digest(pairs) == sha256_tree_digest(list(reversed(pairs)))
    assert sha256_tree_digest(pairs) != sha256_tree_digest([("a", "1"), ("b", "3")])


def test_redaction_hides_secrets_and_keeps_structure():
    raw = {
        "api_key": "sk-secret-value",
        "nested": {"token": "abc"},
        "message": "Authorization: Bearer abcdefghijklmnop",
        "safe": "value",
    }
    cleaned = redact_mapping(raw)
    assert cleaned["api_key"] == "***redacted***"
    assert cleaned["nested"]["token"] == "***redacted***"
    assert "abcdefghijklmnop" not in cleaned["message"]
    assert cleaned["safe"] == "value"
    assert "ghp_" not in redact_text("token ghp_abcdefghijklmnopqrstuvwxyz0123")


def test_sse_frames_and_cursor_parsing():
    from types import SimpleNamespace

    assert parse_cursor("12") == 12
    assert parse_cursor("not-a-number") is None
    assert parse_cursor(None) is None

    frame = format_sse(
        SimpleNamespace(
            id=7,
            project_id="prj_1",
            workflow_id=None,
            build_id="bld_1",
            event_type="build.started",
            schema_version="1.0",
            payload={"ok": True},
            correlation_id=None,
            created_at=None,
        )
    )
    assert frame.startswith("id: 7\n")
    assert "event: build.started" in frame
    assert '\"payload\": {\"ok\": true}' in frame
    assert frame.endswith("\n\n")
