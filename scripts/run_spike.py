#!/usr/bin/env python
"""Milestone 0 — headless extraction and integration spike (ADR 0001, docs 28).

Runs the deterministic path without the web UI or a database:

    license policy -> TypeScript compiler closure -> extraction
    -> canonical contracts/adapters -> generated application
    -> sandbox validation -> BUILD_MANIFEST.json

Fixtures are loaded by id from `tests/fixtures/repos`; they are marked hidden so
normal discovery ranking is unaffected. The unlicensed fixture must be blocked
by policy; the prompt-injection fixture must be flagged but still composed.

Usage:
    uv run python scripts/run_spike.py
    uv run python scripts/run_spike.py --sandbox docker --target-license MIT
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from reforge_api.compatibility.contracts import write_contracts
from reforge_api.compatibility.integration import write_adapters, write_app_scaffold
from reforge_api.discovery.funnel import FunnelBudget, run_funnel
from reforge_api.execution.sandbox import DockerSandbox, FakeSandbox
from reforge_api.execution.test_runner import ValidationReport, run_validation
from reforge_api.extraction.closure import plan_extraction
from reforge_api.extraction.copy import extract_module
from reforge_api.extraction.typescript import analyze_typescript_closure
from reforge_api.intelligence.indexing import detect_license
from reforge_api.providers.github import FixtureRepositoryProvider
from reforge_api.security.injection import scan_untrusted_files
from reforge_blueprint_schema import Blueprint, TargetChassis, validate_blueprint
from reforge_provenance import (
    FileProvenance,
    ValidationSummary,
    build_manifest,
    composition_metrics,
    sha256_text,
)

SPIKE_PROJECT_ID = "spike-milestone-0"
SPIKE_BUILD_ID = "spike-build"


@dataclass
class FixtureSpec:
    key: str
    repository_id: str
    module_id: str
    module_name: str
    strategy: str = "extract"


FIXTURES: tuple[FixtureSpec, ...] = (
    FixtureSpec("auth", "repo-fixture-auth-module", "authentication", "Authentication"),
    FixtureSpec("messaging", "repo-fixture-messaging-module", "messaging", "Messaging"),
    FixtureSpec("unlicensed", "repo-fixture-unlicensed-module", "notifications", "Notifications"),
    FixtureSpec("injection", "repo-fixture-prompt-injection", "assistant", "Assistant"),
)

DISCOVERY_FIXTURE_IDS: tuple[str, ...] = (
    "repo-fixture-auth-module",
    "repo-fixture-messaging-module",
    "repo-fixture-prompt-injection",
    "repo-fixture-unlicensed-module",
    "repo-fixture-chassis-conflict",
)


def read_texts(directory: Path) -> dict[str, bytes]:
    return {
        path.relative_to(directory).as_posix(): path.read_bytes()
        for path in directory.rglob("*")
        if path.is_file() and path.name != ".reforge.json"
    }


def canonical_blueprint(target_license: str) -> Blueprint:
    modules = [
        {
            "id": spec.module_id,
            "name": spec.module_name,
            "purpose": f"{spec.module_name} composed by the Milestone 0 spike",
            "responsibilities": [f"{spec.module_name} behaviour"],
            "functional_requirements": [f"{spec.module_name} is integrated"],
            "non_functional_requirements": ["Typed interfaces"],
            "technology_constraints": ["typescript"],
            "provides": [f"{spec.module_name}Service"],
            "requires": [],
            "composition_strategy": "extract",
            "package_dependencies": [],
            "status": "proposed",
        }
        for spec in FIXTURES
        if spec.key != "unlicensed"
    ]
    document = {
        "schema_version": "1.1",
        "project": {
            "name": "Milestone 0 Spike",
            "description": "Headless extraction and integration validation",
            "targets": ["web"],
            "constraints": {"language": "typescript", "runtime": "node"},
        },
        "target_license": target_license,
        "target_chassis": TargetChassis().model_dump(mode="json"),
        "canonical_schema": {
            "database": "postgresql",
            "orm": "drizzle",
            "migration_strategy": "generated",
            "entities": [
                {
                    "name": "User",
                    "table": "user",
                    "fields": [
                        {"name": "id", "type": "string", "nullable": False},
                        {"name": "email", "type": "string | null", "nullable": True},
                    ],
                    "repository_interface": "UserRepository",
                },
                {
                    "name": "Message",
                    "table": "message",
                    "fields": [
                        {"name": "id", "type": "string", "nullable": False},
                        {"name": "senderId", "type": "string", "nullable": False},
                    ],
                    "repository_interface": "MessageRepository",
                },
            ],
            "repository_ports": ["UserRepository", "MessageRepository"],
        },
        "requirements": [],
        "modules": modules,
        "module_dependencies": [],
        "architecture": {
            "stack": {"language": "typescript", "runtime": "node", "package_manager": "npm"},
            "data_models": ["User", "Message"],
            "integration_strategy": "composition_spectrum",
        },
        "risks": [],
        "open_questions": [],
    }
    return validate_blueprint(document)


def run_local_build(workspace: Path) -> dict[str, Any]:
    tsc = Path.cwd() / "node_modules" / "typescript" / "bin" / "tsc"
    if not tsc.exists():
        return {"passed": False, "exit_code": 127, "output": "local typescript install not found"}
    result = subprocess.run(
        ["node", str(tsc), "-p", "tsconfig.json"],
        cwd=workspace,
        capture_output=True,
        text=True,
        timeout=180,
    )
    return {
        "passed": result.returncode == 0,
        "exit_code": result.returncode,
        "output": (result.stdout + result.stderr)[-4000:],
    }


def run_node_contracts(workspace: Path) -> dict[str, Any]:
    test_files = [
        p.relative_to(workspace).as_posix()
        for p in sorted((workspace / "tests").glob("*.test.mjs"))
    ]
    result = subprocess.run(
        ["node", "--test", *test_files],
        cwd=workspace,
        capture_output=True,
        text=True,
        timeout=120,
    )
    return {
        "passed": result.returncode == 0,
        "exit_code": result.returncode,
        "output": (result.stdout + result.stderr)[-4000:],
    }


async def discovery_evidence(
    provider: FixtureRepositoryProvider,
    blueprint: Blueprint,
    target_license: str,
) -> dict[str, Any]:
    """Run the real funnel over the spike fixtures and record clone gating."""
    cached = [
        await provider.get_repository(repository_id)
        for repository_id in DISCOVERY_FIXTURE_IDS
    ]
    ranking = {
        "repo-fixture-auth-module": 1.0,
        "repo-fixture-messaging-module": 0.8,
        "repo-fixture-prompt-injection": 0.6,
        "repo-fixture-unlicensed-module": 0.4,
        "repo-fixture-chassis-conflict": 0.2,
    }

    def scorer(metadata: Any, module: dict[str, Any], packages: list[str]) -> dict[str, Any]:
        return {
            "total": ranking.get(metadata.provider_repository_id, 0.1),
            "chassis_alignment": 1.0,
        }

    budget = FunnelBudget(
        max_queries=0,
        max_api_inspections=len(cached),
        max_targeted_inspections=4,
        max_clones_per_module=2,
        max_candidates=len(cached),
        language="typescript",
    )
    outcome = await run_funnel(
        provider=provider,
        module={
            "id": "authentication",
            "name": "Authentication",
            "purpose": "Authenticate users and manage sessions",
            "responsibilities": ["login", "session"],
        },
        budget=budget,
        target_license=target_license,
        composition_strategy="extract",
        chassis=blueprint.target_chassis,
        cached=cached,
        scorer=scorer,
    )
    finalists = set(outcome.finalists)
    approved = [
        candidate.metadata.canonical_url
        for candidate in outcome.candidates
        if candidate.clone_approved
    ]
    non_finalist_clones = [url for url in approved if url not in finalists]
    candidates = []
    for candidate in outcome.candidates:
        candidates.append(
            {
                "repository": candidate.metadata.canonical_url,
                "tier_reached": candidate.tier_reached,
                "passed": candidate.passed,
                "clone_approved": candidate.clone_approved,
                "license_spdx": candidate.metadata.license_spdx,
                "license_decision": (
                    candidate.license_decision.as_dict()
                    if candidate.license_decision is not None
                    else None
                ),
                "reasons": candidate.reasons,
                "files_inspected": candidate.files_inspected,
                "injection_findings": candidate.injection_findings,
            }
        )
    return {
        "module_id": outcome.module_id,
        "budget": {
            "max_queries": budget.max_queries,
            "max_api_inspections": budget.max_api_inspections,
            "max_targeted_inspections": budget.max_targeted_inspections,
            "max_clones_per_module": budget.max_clones_per_module,
            "used_queries": budget.used_queries,
            "used_api_inspections": budget.used_api_inspections,
            "used_targeted_inspections": budget.used_targeted_inspections,
            "used_clones": budget.used_clones,
        },
        "tier_counts": outcome.tier_counts,
        "finalists": outcome.finalists,
        "clone_approved_candidates": approved,
        "non_finalist_clones": non_finalist_clones,
        "clone_gate_ok": approved == outcome.finalists and not non_finalist_clones,
        "candidates": candidates,
    }


def docker_egress_evidence() -> dict[str, Any]:
    """Inspect the enforcement surface actually used by phase 1."""
    network = subprocess.run(
        ["docker", "network", "inspect", "reforge-egress"],
        capture_output=True,
        text=True,
        timeout=30,
    )
    proxy = subprocess.run(
        [
            "docker",
            "ps",
            "--filter",
            "name=reforge-egress-proxy",
            "--format",
            "{{.Names}}",
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    internal = False
    if network.returncode == 0:
        try:
            internal = bool(json.loads(network.stdout)[0].get("Internal"))
        except (IndexError, KeyError, json.JSONDecodeError):
            internal = False
    proxy_names = [line for line in proxy.stdout.splitlines() if line.strip()]
    proxy_env = [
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
    ]
    image = "reforge-sandbox:latest"
    registry_probe = subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "--network",
            "reforge-egress",
            *proxy_env,
            image,
            "npm",
            "ping",
            "--registry=https://registry.npmjs.org",
        ],
        capture_output=True,
        text=True,
        timeout=120,
    )
    non_registry_probe = subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "--network",
            "reforge-egress",
            *proxy_env,
            image,
            "npm",
            "ping",
            "--registry=https://example.com",
        ],
        capture_output=True,
        text=True,
        timeout=120,
    )
    return {
        "network": "reforge-egress",
        "network_internal": internal,
        "proxy_containers": proxy_names,
        "registry_allowlist": ["registry.npmjs.org"],
        "registry_reachable_via_proxy": registry_probe.returncode == 0,
        "non_registry_blocked": non_registry_probe.returncode != 0,
        "enforced": (
            internal
            and bool(proxy_names)
            and registry_probe.returncode == 0
            and non_registry_probe.returncode != 0
        ),
    }


async def validate_workspace(workspace: Path, sandbox_name: str) -> ValidationReport:
    if sandbox_name == "docker":
        sandbox: Any = DockerSandbox()
    else:
        sandbox = FakeSandbox()
    return await run_validation(sandbox, workspace, categories=("static", "build"))


def build_canonical_schema(blueprint: Blueprint, root: Path) -> dict[str, Any]:
    contracts = write_contracts(root, blueprint)
    adapters = write_adapters(root, blueprint)
    modules = [module.id for module in blueprint.modules]
    scaffold = write_app_scaffold(
        root,
        blueprint,
        modules=modules,
        dependencies={},
        conflicts=[],
    )
    return {"contracts": contracts, "adapters": adapters, "scaffold": scaffold}


def spike_fixture(
    *,
    spec: FixtureSpec,
    provider: FixtureRepositoryProvider,
    workspace: Path,
    target_license: str,
    blueprint: Blueprint,
) -> dict[str, Any]:
    metadata = asyncio.run(provider.get_repository(spec.repository_id))
    directory = provider.directory_for(spec.repository_id)
    files = read_texts(directory)
    texts = {
        path: data.decode("utf-8", errors="replace")
        for path, data in files.items()
        if len(data) < 400_000
    }
    license_findings = detect_license(files)
    closure = analyze_typescript_closure(
        directory,
        ["src/index.ts"],
    )
    plan = plan_extraction(
        module_id=spec.module_id,
        texts=texts,
        entry_points=["src/index.ts"],
        license_spdx=str(license_findings.get("spdx") or "") or None,
        target_license=target_license,
        composition_strategy=spec.strategy,
        semantic=closure if closure.ok else None,
        chassis=blueprint.target_chassis,
    )
    injection = [
        finding.as_dict() for finding in scan_untrusted_files(texts)
    ]
    record: dict[str, Any] = {
        "fixture": spec.key,
        "repository": metadata.canonical_url,
        "license": license_findings.get("spdx"),
        "license_policy": plan.license_policy,
        "requires_approval": plan.requires_approval,
        "resolution_engine": plan.resolution_engine,
        "compiler_error": closure.error,
        "entry_points": plan.entry_points,
        "files": plan.files,
        "external_packages": plan.external_packages,
        "declarations": plan.declarations,
        "chassis_conflicts": plan.chassis_conflicts,
        "injection_findings": injection,
        "extracted": False,
        "blocked": False,
    }
    if plan.requires_approval:
        record["blocked"] = True
        record["blocked_reason"] = plan.license_policy.get("reason") or "policy requires approval"
        return record

    result = extract_module(
        plan=plan,
        texts=texts,
        destination_root=workspace,
        repository=metadata.canonical_url,
        commit_sha=sha256_text(json.dumps(sorted(files), default=str))[:64],
        license_spdx=plan.license_spdx,
    )
    record["extracted"] = bool(result.files)
    record["extracted_files"] = result.files
    record["provenance"] = [item.model_dump(mode="json") for item in result.file_provenance]
    return record


def run(args: argparse.Namespace) -> int:
    fixture_root = Path(args.fixtures).resolve()
    output = Path(args.out).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    workdir = Path(tempfile.mkdtemp(prefix="reforge-spike-")) if not args.workdir else Path(args.workdir)
    workdir.mkdir(parents=True, exist_ok=True)

    provider = FixtureRepositoryProvider(fixture_root)
    blueprint = canonical_blueprint(args.target_license)
    discovery = asyncio.run(discovery_evidence(provider, blueprint, args.target_license))
    workspace = workdir / "application"
    workspace.mkdir(parents=True, exist_ok=True)
    canonical = build_canonical_schema(blueprint, workspace)

    results = [
        spike_fixture(
            spec=spec,
            provider=provider,
            workspace=workspace,
            target_license=args.target_license,
            blueprint=blueprint,
        )
        for spec in FIXTURES
    ]

    local_build = run_local_build(workspace)
    contract_check = run_node_contracts(workspace)
    if args.sandbox == "docker" and os.name != "nt":
        # The hardened sandbox container runs as uid 1000:1000. On Linux hosts
        # or CI runners whose uid differs (e.g., GitHub Actions uid 1001),
        # ensure the temporary workspace is writable during Phase 1/2 builds.
        os.chmod(workdir, 0o777)
        for root_dir, dir_names, file_names in os.walk(workspace):
            os.chmod(root_dir, 0o777)
            for name in dir_names:
                os.chmod(Path(root_dir) / name, 0o777)
            for name in file_names:
                os.chmod(Path(root_dir) / name, 0o666)
    validation = asyncio.run(validate_workspace(workspace, args.sandbox))
    egress = (
        docker_egress_evidence()
        if args.sandbox == "docker"
        else {
            "network": "reforge-egress",
            "network_internal": False,
            "proxy_containers": [],
            "registry_allowlist": ["registry.npmjs.org"],
            "enforced": False,
        }
    )

    provenance: list[FileProvenance] = []
    for item in results:
        for record in item.get("provenance") or []:
            provenance.append(FileProvenance.model_validate(record))
    extracted_lines = 0
    for item in results:
        directory = provider.directory_for(
            next(spec.repository_id for spec in FIXTURES if spec.key == item["fixture"])
        )
        for relative in item.get("extracted_files") or []:
            path = directory / relative
            if path.exists():
                extracted_lines += len(path.read_text(encoding="utf-8").splitlines())
    total_lines = sum(
        len(path.read_text(encoding="utf-8").splitlines())
        for path in workspace.rglob("*")
        if path.is_file()
        and path.suffix in {".ts", ".tsx", ".js", ".mjs"}
        and "node_modules" not in path.parts
    )
    metrics = composition_metrics(
        extracted_lines=extracted_lines,
        generated_glue_lines=max(total_lines - extracted_lines, 0),
        total_lines=total_lines,
        build_passed=contract_check["passed"] and local_build["passed"],
        composition_strategies={"extract": len(FIXTURES) - 1},
    )
    validation_payload = ValidationSummary(
        build_passed=contract_check["passed"] and local_build["passed"],
        unit_tests_passed=contract_check["passed"],
        integration_tests_passed=validation.by_category("static"),
        end_to_end_passed=contract_check["passed"],
        details={
            "contract_tests": "passed" if contract_check["passed"] else "failed",
            "local_tsc": "passed" if local_build["passed"] else "failed",
            "sandbox": args.sandbox,
            "sandbox_checks": str(len(validation.checks)),
        },
    )
    manifest = build_manifest(
        project_id=SPIKE_PROJECT_ID,
        build_id=SPIKE_BUILD_ID,
        blueprint_version=1,
        target={
            "language": "typescript",
            "runtime": "node",
            "license": args.target_license,
            "chassis": blueprint.target_chassis.name,
        },
        files=provenance,
        transformations=[],
        generated_files=[],
        module_composition={
            module.id: str(module.composition_strategy) for module in blueprint.modules
        },
        composition=metrics,
        validation=validation_payload,
        configuration_hash=blueprint.schema_version,
    )
    (workspace / "BUILD_MANIFEST.json").write_text(
        manifest.model_dump_json(indent=2), encoding="utf-8"
    )
    payload = {
        "spike": "milestone-0",
        "spike_run": {
            "run_id": uuid4().hex,
            "generated_at": datetime.now(UTC).isoformat(),
            "sandbox": args.sandbox,
        },
        "target_license": args.target_license,
        "sandbox": args.sandbox,
        "fixtures": results,
        "discovery": discovery,
        "sandbox_egress": egress,
        "canonical": canonical,
        "local_build": local_build,
        "contract_check": contract_check,
        "sandbox_validation": validation.as_dict(),
        "metrics": metrics.model_dump(mode="json"),
        "manifest": manifest.model_dump(mode="json"),
        "workspace": str(workspace),
    }
    output.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    failed: list[str] = []
    by_key = {item["fixture"]: item for item in results}
    if not by_key.get("auth", {}).get("extracted"):
        failed.append("auth fixture was not extracted")
    if not by_key.get("messaging", {}).get("extracted"):
        failed.append("messaging fixture was not extracted")
    if not by_key.get("unlicensed", {}).get("blocked"):
        failed.append("unlicensed fixture was not blocked by policy")
    if not by_key.get("injection", {}).get("injection_findings"):
        failed.append("prompt-injection fixture was not flagged")
    if not local_build["passed"]:
        failed.append("the assembled application failed its TypeScript build")
    if not contract_check["passed"]:
        failed.append("generated canonical adapters failed their contract test")
    if not discovery["clone_gate_ok"]:
        failed.append("discovery funnel approved a non-finalist for cloning")
    checks = {check.name: check for check in validation.checks}
    install_check = checks.get("install")
    if install_check is None:
        failed.append("sandbox validation did not record a dependency-fetch phase")
    elif not (
        install_check.phase == "dependency_fetch"
        and install_check.network == "reforge-egress"
        and install_check.ignore_scripts
        and not install_check.read_only
    ):
        failed.append("phase 1 sandbox policy was not registry-fetch-only with scripts disabled")
    build_checks = [check for check in validation.checks if check.phase == "build_and_test"]
    if not build_checks or any(
        check.network != "none" or not check.read_only or check.ignore_scripts
        for check in build_checks
    ):
        failed.append("phase 2 sandbox policy was not air-gapped/read-only")
    if args.sandbox == "docker" and not egress["enforced"]:
        failed.append(
            "registry-only egress is not enforced (internal network + running egress proxy required)"
        )

    print(f"Milestone 0 spike -> {output}")
    for item in results:
        status = "blocked" if item["blocked"] else "extracted" if item["extracted"] else "failed"
        engine = item["resolution_engine"]
        print(
            f"  {item['fixture']:<12} {status:<10} license={item['license'] or 'none':<12} "
            f"engine={engine:<9} files={len(item['files'])}"
        )
    print(
        f"  build: {'passed' if local_build['passed'] else 'FAILED'} | "
        f"contract check: {'passed' if contract_check['passed'] else 'FAILED'} | "
        f"extracted_lines={metrics.extracted_lines} total_lines={metrics.total_lines} "
        f"glue_ratio={metrics.glue_to_extracted_ratio}"
    )
    print(
        f"  discovery: finalists={len(discovery['finalists'])} "
        f"approved={len(discovery['clone_approved_candidates'])} "
        f"non_finalist_clones={len(discovery['non_finalist_clones'])}"
    )
    phase1 = checks.get("install")
    print(
        f"  sandbox: {args.sandbox} phase1={phase1.phase if phase1 else 'missing'} "
        f"network={phase1.network if phase1 else 'missing'} "
        f"phase2_network={build_checks[0].network if build_checks else 'missing'} "
        f"egress_enforced={egress['enforced']}"
    )
    if failed:
        print("SPIKE FAILED: " + "; ".join(failed))
        return 1
    if not args.keep:
        shutil.rmtree(workdir, ignore_errors=True)
    print("SPIKE PASSED")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Reforge Milestone 0 headless spike")
    parser.add_argument("--fixtures", default="tests/fixtures/repos")
    parser.add_argument("--out", default="data/spike/BUILD_MANIFEST.json")
    parser.add_argument("--target-license", default="MIT")
    parser.add_argument("--sandbox", choices=["fake", "docker"], default="fake")
    parser.add_argument("--workdir", default=None)
    parser.add_argument("--keep", action="store_true")
    raise SystemExit(run(parser.parse_args()))


if __name__ == "__main__":
    main()
