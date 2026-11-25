"""Contract-first integration: canonical models and module contracts (docs 12.1-12.3)."""

from __future__ import annotations

import json
from pathlib import Path

from reforge_blueprint_schema import Blueprint, Module

from reforge_api.security.policies import assert_operation_allowed

CANONICAL_MODEL_FIELDS: dict[str, list[tuple[str, str]]] = {
    "User": [
        ("id", "string"),
        ("email", "string | undefined"),
        ("displayName", "string"),
        ("createdAt", "string"),
    ],
    "Message": [
        ("id", "string"),
        ("conversationId", "string"),
        ("senderId", "string"),
        ("content", "string"),
        ("createdAt", "string"),
    ],
    "File": [
        ("id", "string"),
        ("ownerId", "string"),
        ("name", "string"),
        ("size", "number"),
        ("url", "string"),
    ],
    "Notification": [
        ("id", "string"),
        ("userId", "string"),
        ("kind", "string"),
        ("payload", "Record<string, unknown>"),
        ("createdAt", "string"),
    ],
}

MODEL_PREFIX = "Reforge"


def _camel(value: str) -> str:
    parts = [part for part in value.replace("-", " ").replace("_", " ").split() if part]
    return parts[0].lower() + "".join(part.capitalize() for part in parts[1:]) if parts else value


def canonical_models_ts(blueprint: Blueprint) -> str:
    """Generate the canonical internal models every adapter maps onto."""
    requested = {model.lower() for model in blueprint.architecture.data_models}
    lines = [
        "// Canonical internal models generated from the approved blueprint.",
        "// Adapters map source-specific shapes onto these types; extracted source",
        "// must never leak its own user/message shape across a module boundary.",
        "",
    ]
    # The typed adapters always map users and messages, so those canonical models
    # exist even when the blueprint only names other data models.
    always = {"user", "message"}
    generated: list[str] = []
    for model, fields in CANONICAL_MODEL_FIELDS.items():
        if requested and model.lower() not in requested and model.lower() not in always:
            continue
        generated.append(model)
        lines.append(f"export interface {MODEL_PREFIX}{model} {{")
        for field_name, field_type in fields:
            lines.append(f"  readonly {field_name}: {field_type};")
        lines.append("}")
        lines.append("")

    if "User" not in generated:
        lines.append("export interface ReforgeUser {")
        for field_name, field_type in CANONICAL_MODEL_FIELDS["User"]:
            lines.append(f"  readonly {field_name}: {field_type};")
        lines.append("}")
        lines.append("")
        generated.append("User")

    lines.append("export interface AuditEvent {")
    lines.append("  readonly id: string;")
    lines.append("  readonly actorId: string | undefined;")
    lines.append("  readonly action: string;")
    lines.append("  readonly createdAt: string;")
    lines.append("}")
    lines.append("")
    lines.append(f"export type CanonicalModel = {' | '.join(MODEL_PREFIX + model for model in generated)};")
    lines.append("")
    return "\n".join(lines)


def contract_ts(module: Module) -> str:
    provides = ", ".join(json.dumps(value) for value in module.provides) or ""
    requires = ", ".join(json.dumps(value) for value in module.requires) or ""
    interface = f"{_camel(module.id)}"
    lines = [
        f"// Contract for module '{module.id}' - generated from the approved blueprint.",
        f"export interface {interface[0].upper() + interface[1:]}Contract {{",
        f"  readonly moduleId: {json.dumps(module.id)};",
        f"  readonly provides: readonly [{provides}];",
        f"  readonly requires: readonly [{requires}];",
    ]
    if module.contract:
        if module.contract.events:
            events = ", ".join(json.dumps(event) for event in module.contract.events)
            lines.append(f"  readonly events: readonly [{events}];")
        if module.contract.config:
            config = ", ".join(json.dumps(value) for value in module.contract.config)
            lines.append(f"  readonly config: readonly [{config}];")
        if module.contract.inputs:
            lines.append(
                f"  readonly inputs: Readonly<Record<string, string>>; // {json.dumps(module.contract.inputs)}"
            )
        if module.contract.outputs:
            lines.append(
                f"  readonly outputs: Readonly<Record<string, string>>; // {json.dumps(module.contract.outputs)}"
            )
    lines.append("}")
    lines.append("")
    return "\n".join(lines)


def write_contracts(root: Path, blueprint: Blueprint) -> list[str]:
    """Write canonical models and one contract file per module into the workspace."""
    assert_operation_allowed("write_source")
    contracts_dir = root / "src" / "contracts"
    contracts_dir.mkdir(parents=True, exist_ok=True)
    written: list[str] = []

    models_path = contracts_dir / "models.ts"
    models_path.write_text(canonical_models_ts(blueprint), encoding="utf-8")
    written.append(models_path.relative_to(root).as_posix())

    exports: list[str] = ["export * from './models.js';"]
    for module in blueprint.modules:
        path = contracts_dir / f"{module.id}.ts"
        path.write_text(contract_ts(module), encoding="utf-8")
        written.append(path.relative_to(root).as_posix())
        exports.append(f"export * from './{module.id}.js';")

    index_path = contracts_dir / "index.ts"
    index_path.write_text("\n".join(exports) + "\n", encoding="utf-8")
    written.append(index_path.relative_to(root).as_posix())
    return written
