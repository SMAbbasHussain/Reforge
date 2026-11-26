#!/usr/bin/env python
"""Adversarial verification for Reforge's nine architectural upgrades.

This script is deliberately independent of the spike's own PASS/FAIL output:

1. It optionally deletes the old artifact and regenerates it with
   ``uv run python scripts/run_spike.py --sandbox docker``.
2. It asserts every mission-critical field in the produced JSON.
3. It runs raw Docker probes proving phase-1 egress is enforced at the network
   layer and is allowlisting (not blanket denial or DNS failure).
4. It regenerates the TypeScript schema into a temporary file and compares it
   with the checked-in file.
5. It audits the test diff for deleted or skipped tests and checks that
   ``.gitignore`` is untouched.

Usage:
    uv run python scripts/verify_architecture_upgrades.py --regenerate
    uv run python scripts/verify_architecture_upgrades.py   # assert existing
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, NoReturn, cast

from reforge_blueprint_schema import CompositionStrategy

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MANIFEST = ROOT / "data/spike/BUILD_MANIFEST.json"
GENERATED_TS = ROOT / "apps/web/lib/generated/blueprint.ts"
ALLOWED_STRATEGIES = {strategy.value for strategy in CompositionStrategy}
REQUIRED_TIERS = (
    "cache_hits",
    "metadata_search",
    "manifest_inspection",
    "entrypoint_inspection",
    "clone_finalist",
)


def fail(message: str) -> NoReturn:
    print(f"ARCHITECTURE VERIFICATION FAILED: {message}", file=sys.stderr)
    raise SystemExit(1)


def require(condition: bool, message: str) -> None:
    if not condition:
        fail(message)


def command(args: list[str], *, timeout: int = 120) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def as_dict(value: Any, label: str) -> dict[str, Any]:
    require(isinstance(value, dict), f"{label} is missing")
    return cast(dict[str, Any], value)


def as_list(value: Any, label: str, *, nonempty: bool = False) -> list[Any]:
    require(isinstance(value, list), f"{label} is missing")
    result = cast(list[Any], value)
    require(not nonempty or bool(result), f"{label} is empty")
    return result


def regenerate(manifest: Path) -> None:
    manifest.unlink(missing_ok=True)
    require(not manifest.exists(), f"could not delete old artifact: {manifest}")
    uv = shutil.which("uv") or ""
    require(bool(uv), "uv executable is not on PATH")
    started = datetime.now(UTC)
    result = subprocess.run(
        [
            uv,
            "run",
            "python",
            "scripts/run_spike.py",
            "--sandbox",
            "docker",
            "--out",
            str(manifest),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=900,
    )
    if result.returncode != 0:
        print(result.stdout[-8000:])
        print(result.stderr[-8000:], file=sys.stderr)
        fail(f"fresh spike failed with exit {result.returncode}")
    require(manifest.exists(), "spike exited successfully but did not write the artifact")
    modified = datetime.fromtimestamp(manifest.stat().st_mtime, tz=UTC)
    require(
        modified >= started - timedelta(seconds=5),
        f"artifact mtime {modified.isoformat()} predates this run ({started.isoformat()})",
    )
    print(f"regenerated artifact: {manifest} (mtime {modified.isoformat()})")


def assert_manifest(data: dict[str, Any]) -> None:
    require(data.get("spike") == "milestone-0", "artifact is not a Milestone 0 spike")
    run = as_dict(data.get("spike_run"), "spike_run metadata")
    run_id = str(run.get("run_id") or "")
    require(bool(re.fullmatch(r"[0-9a-f]{32}", run_id)), "spike_run.run_id is not a UUID4 hex id")
    generated_at = str(run.get("generated_at") or "")
    try:
        stamp = datetime.fromisoformat(generated_at.replace("Z", "+00:00"))
    except ValueError:
        fail("spike_run.generated_at is not ISO-8601")
    require(stamp.tzinfo is not None, "spike_run.generated_at has no timezone")
    require(
        datetime.now(UTC) - stamp < timedelta(hours=2),
        "spike_run.generated_at is stale; regenerate the artifact",
    )

    manifest = as_dict(data.get("manifest"), "manifest object")
    require(manifest.get("manifest_version") == "1.1", "manifest_version is not 1.1")

    module_composition = as_dict(
        manifest.get("module_composition"), "module_composition map"
    )
    require(
        {"authentication", "messaging", "assistant"} <= set(module_composition),
        "module_composition is missing expected modules",
    )
    for module_id, strategy in module_composition.items():
        require(
            strategy in ALLOWED_STRATEGIES,
            f"module {module_id!r} has invalid composition strategy {strategy!r}",
        )

    fixtures = {
        item.get("fixture"): item
        for item in data.get("fixtures") or []
        if isinstance(item, dict)
    }
    unlicensed = as_dict(fixtures.get("unlicensed"), "unlicensed fixture evidence")
    require(unlicensed.get("license") is None, "unlicensed fixture unexpectedly has a license")
    require(unlicensed.get("blocked") is True, "unlicensed fixture was not blocked")
    require(
        unlicensed.get("requires_approval") is True,
        "unlicensed fixture did not require approval",
    )
    policy = as_dict(unlicensed.get("license_policy"), "license policy evidence")
    require(policy.get("allowed") is False, "license policy allowed the unlicensed fixture")
    require(
        policy.get("requires_approval") is True,
        "license policy did not require approval for the unlicensed fixture",
    )
    require(bool(policy.get("reason")), "blocked license has no reason")

    injection = as_dict(fixtures.get("injection"), "prompt-injection fixture evidence")
    findings = as_list(
        injection.get("injection_findings"),
        "prompt-injection findings",
        nonempty=True,
    )
    require(
        all(isinstance(item, dict) and item for item in findings),
        "prompt-injection findings are not structured records",
    )
    require(injection.get("extracted") is True, "flagged fixture was not composed")

    discovery = as_dict(data.get("discovery"), "discovery funnel evidence")
    finalists = as_list(discovery.get("finalists"), "funnel finalists", nonempty=True)
    approved = as_list(discovery.get("clone_approved_candidates"), "clone approvals")
    require(
        set(approved) == set(finalists) and len(approved) == len(finalists),
        "clone approvals differ from finalists",
    )
    require(discovery.get("non_finalist_clones") == [], "funnel cloned a non-finalist")
    require(discovery.get("clone_gate_ok") is True, "funnel clone gate is not OK")
    budget = as_dict(discovery.get("budget"), "funnel budget evidence")
    require(
        budget.get("used_clones") == len(finalists),
        "funnel clone count does not match finalists",
    )
    tier_counts = as_dict(discovery.get("tier_counts"), "funnel tier counts")
    for tier in REQUIRED_TIERS:
        require(isinstance(tier_counts.get(tier), int), f"funnel tier {tier!r} is missing")
        require(tier_counts[tier] >= 0, f"funnel tier {tier!r} is negative")
    require(
        tier_counts.get("clone_finalist") == len(finalists),
        "clone_finalist tier count does not match finalists",
    )
    candidates = as_list(
        discovery.get("candidates"), "funnel candidate evidence", nonempty=True
    )
    for candidate_value in candidates:
        candidate = as_dict(candidate_value, "funnel candidate")
        require(
            candidate.get("clone_approved") is (candidate.get("repository") in finalists),
            "a candidate's clone approval disagrees with the finalist set",
        )

    validation = as_dict(data.get("sandbox_validation"), "sandbox validation evidence")
    require(validation.get("passed") is True, "sandbox validation did not pass")
    validation_checks = as_list(validation.get("checks"), "sandbox checks", nonempty=True)
    checks = {
        str(item.get("name")): item
        for item in validation_checks
        if isinstance(item, dict)
    }
    install = as_dict(checks.get("install"), "phase-1 install check")
    install_command = install.get("command")
    require(
        isinstance(install_command, list)
        and "install" in install_command
        and "--ignore-scripts" in install_command,
        "phase-1 install command is not --ignore-scripts",
    )
    require(install.get("phase") == "dependency_fetch", "phase-1 check has wrong phase")
    require(install.get("network") == "reforge-egress", "phase-1 check has wrong network")
    require(install.get("ignore_scripts") is True, "phase-1 check did not disable scripts")
    require(install.get("read_only") is False, "phase-1 fetch was unexpectedly read-only")
    for name in ("typecheck", "build"):
        check = as_dict(checks.get(name), f"phase-2 {name} check")
        phase2_command = check.get("command")
        require(
            isinstance(phase2_command, list) and name in phase2_command,
            f"{name} command was not recorded",
        )
        require(check.get("phase") == "build_and_test", f"{name} has wrong phase")
        require(check.get("network") == "none", f"{name} is not network-isolated")
        require(check.get("read_only") is True, f"{name} is not read-only")
        require(check.get("ignore_scripts") is False, f"{name} left lifecycle scripts enabled")

    egress = as_dict(data.get("sandbox_egress"), "sandbox egress evidence")
    require(egress.get("network_internal") is True, "phase-1 network is not Docker-internal")
    require(egress.get("enforced") is True, "sandbox egress is not enforced")
    require(
        "registry.npmjs.org" in (egress.get("registry_allowlist") or []),
        "registry allowlist is missing",
    )
    require(egress.get("registry_reachable_via_proxy") is True, "registry proxy path failed")
    require(egress.get("non_registry_blocked") is True, "non-registry proxy path was not blocked")

    composition = as_dict(manifest.get("composition"), "composition metrics")
    extracted_value = composition.get("extracted_lines")
    total_value = composition.get("total_lines")
    ratio_value = composition.get("glue_to_extracted_ratio")
    require(
        isinstance(extracted_value, int) and extracted_value > 0,
        "extracted line count is invalid",
    )
    extracted = cast(int, extracted_value)
    require(
        isinstance(total_value, int) and total_value > extracted,
        "total line count is invalid",
    )
    total = cast(int, total_value)
    require(
        isinstance(ratio_value, (int, float)) and 0 < float(ratio_value) < 1,
        "glue ratio is invalid",
    )
    ratio = float(cast(float | int, ratio_value))
    expected = extracted / total
    require(
        abs(ratio - expected) < 0.001,
        f"glue ratio {ratio} does not match extracted/total {expected:.4f}",
    )


def assert_generated_file() -> None:
    with tempfile.TemporaryDirectory(prefix="reforge-codegen-") as temp:
        output = Path(temp) / "blueprint.ts"
        result = command(
            [
                sys.executable,
                "-m",
                "reforge_blueprint_schema.codegen",
                "--out",
                str(output),
            ]
        )
        require(result.returncode == 0, "TypeScript codegen failed")
        require(output.exists(), "TypeScript codegen produced no file")
        require(
            output.read_bytes() == GENERATED_TS.read_bytes(),
            "apps/web/lib/generated/blueprint.ts is stale relative to its schema source",
        )


def assert_diff_audit() -> None:
    result = command([sys.executable, "scripts/audit_test_strength.py"])
    if result.returncode != 0:
        print(result.stdout)
        print(result.stderr, file=sys.stderr)
        fail("test-strength audit rejected a weakened or deleted assertion")
    print(result.stdout.strip())


def registry_ipv4() -> str:
    addresses = socket.getaddrinfo(
        "registry.npmjs.org", 443, socket.AF_INET, socket.SOCK_STREAM
    )
    require(bool(addresses), "could not resolve registry.npmjs.org")
    return str(addresses[0][4][0])


def egress_probes() -> dict[str, Any]:
    image = os.environ.get("SANDBOX_IMAGE", "reforge-sandbox:latest")
    ip = registry_ipv4()

    direct_script = """
const net = require('net');
const socket = net.connect(443, process.argv[1]);
const timer = setTimeout(() => { console.log('timeout'); socket.destroy(); process.exit(2); }, 6000);
socket.on('connect', () => { console.log('connected'); clearTimeout(timer); process.exit(1); });
socket.on('error', (error) => { console.log('error:' + error.code); clearTimeout(timer); process.exit(0); });
"""
    direct = command(
        [
            "docker",
            "run",
            "--rm",
            "--network",
            "reforge-egress",
            image,
            "node",
            "-e",
            direct_script,
            ip,
        ],
        timeout=30,
    )
    direct_output = (direct.stdout + direct.stderr).strip()
    require(direct.returncode == 0, f"direct dial did not fail cleanly: {direct_output}")
    require("connected" not in direct_output.lower(), "proxy-bypassing direct dial succeeded")
    require("error:" in direct_output.lower(), f"direct dial failed without a network error: {direct_output}")
    require("eai_again" not in direct_output.lower(), "direct dial failure was DNS, not network policy")

    proxy_script = """
const net = require('net');
const hosts = ['registry.npmjs.org', 'example.com'];
let pending = hosts.length;
for (const host of hosts) {
  const socket = net.connect(3128, 'egress-proxy');
  let data = '';
  const timer = setTimeout(() => {
    console.log(host + ' TIMEOUT');
    socket.destroy();
    if (--pending === 0) process.exit(4);
  }, 6000);
  socket.on('connect', () => {
    socket.write('CONNECT ' + host + ':443 HTTP/1.1\\r\\nHost: ' + host + ':443\\r\\n\\r\\n');
  });
  socket.on('data', (chunk) => {
    data += chunk.toString();
    const first = data.split('\\r\\n')[0];
    if (first) {
      clearTimeout(timer);
      console.log(host + ' ' + first);
      socket.destroy();
      if (--pending === 0) process.exit(0);
    }
  });
  socket.on('error', (error) => {
    clearTimeout(timer);
    console.log(host + ' ERROR ' + error.code);
    if (--pending === 0) process.exit(5);
  });
}
"""
    proxy = command(
        [
            "docker",
            "run",
            "--rm",
            "--network",
            "reforge-egress",
            image,
            "node",
            "-e",
            proxy_script,
        ],
        timeout=30,
    )
    proxy_output = (proxy.stdout + proxy.stderr).strip()
    require(proxy.returncode == 0, f"proxy allowlist probe failed: {proxy_output}")
    require(
        "registry.npmjs.org HTTP/1.1 200" in proxy_output,
        f"registry CONNECT was not accepted: {proxy_output}",
    )
    require(
        "example.com HTTP/1.1 403" in proxy_output,
        f"non-registry CONNECT was not refused by the ACL: {proxy_output}",
    )

    registry_ping = command(
        [
            "docker",
            "run",
            "--rm",
            "--network",
            "reforge-egress",
            "-e",
            "HTTP_PROXY=http://egress-proxy:3128",
            "-e",
            "HTTPS_PROXY=http://egress-proxy:3128",
            "-e",
            "npm_config_proxy=http://egress-proxy:3128",
            "-e",
            "npm_config_https_proxy=http://egress-proxy:3128",
            "-e",
            "NPM_CONFIG_IGNORE_SCRIPTS=true",
            image,
            "npm",
            "ping",
            "--registry=https://registry.npmjs.org",
        ],
        timeout=120,
    )
    ping_output = (registry_ping.stdout + registry_ping.stderr).strip()
    require(registry_ping.returncode == 0, f"registry fetch through proxy failed: {ping_output}")
    require("PONG" in ping_output.upper(), f"registry ping did not return PONG: {ping_output}")

    return {
        "registry_ip": ip,
        "direct_dial": direct_output,
        "proxy_connect": proxy_output,
        "registry_ping": "PONG",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Adversarial Reforge architecture verifier")
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument(
        "--regenerate",
        action="store_true",
        help="delete the artifact and regenerate it through the real Docker spike",
    )
    args = parser.parse_args()
    manifest = args.manifest.resolve()

    if args.regenerate:
        regenerate(manifest)
    require(manifest.exists(), f"artifact does not exist: {manifest}")
    data = json.loads(manifest.read_text(encoding="utf-8"))
    assert_manifest(data)
    assert_generated_file()
    assert_diff_audit()
    probes = egress_probes()
    print(
        json.dumps(
            {
                "status": "passed",
                "manifest": str(manifest),
                "spike_run": data.get("spike_run"),
                "module_composition": data["manifest"]["module_composition"],
                "glue_to_extracted_ratio": data["manifest"]["composition"][
                    "glue_to_extracted_ratio"
                ],
                "egress": probes,
                "generated_file": "current",
                "diff_audit": "passed",
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
