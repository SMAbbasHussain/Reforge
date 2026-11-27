"""Unit tests for secret scanning and automatic redaction in security validation."""

from __future__ import annotations

from pathlib import Path

from reforge_api.execution.test_runner import redact_secrets, scan_for_secrets


def test_redact_secrets_cleans_upstream_literal_and_passes_rescan(tmp_path: Path) -> None:
    mod_file = tmp_path / "src" / "modules" / "mod-003" / "lib" / "audiostat.ts"
    mod_file.parent.mkdir(parents=True, exist_ok=True)
    mod_file.write_text(
        'export const url = "https://example.s3.amazonaws.com/full.json?AWSAccessKeyId=AKIAJRDFEY23UEVW42BQ";\n',
        encoding="utf-8",
    )

    findings_before = scan_for_secrets(tmp_path)
    assert findings_before == ["src/modules/mod-003/lib/audiostat.ts"]

    redacted = redact_secrets(tmp_path)
    assert redacted == ["src/modules/mod-003/lib/audiostat.ts"]
    assert "AKIAJRDFEY23UEVW42BQ" not in mod_file.read_text(encoding="utf-8")
    assert "REDACTED_SECRET" in mod_file.read_text(encoding="utf-8")

    findings_after = scan_for_secrets(tmp_path)
    assert findings_after == []
