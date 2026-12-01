"""Turn evaluated reuse surfaces into an approved integration contract.

The composition priority (hosted API → SDK/package → deployable service →
source → generated glue) must be decided while the blueprint is still being
planned. This module converts the winning candidate's evidence into a
persisted :class:`ModuleIntegration` contract plus the composition strategy the
current plan should use, and applies it as a new blueprint version so the
existing immutable approval gate keeps working.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from reforge_blueprint_schema import Module

DECLARED_PRIORITY: dict[str, int] = {
    # Mirrors the mandated surface priority: a declared package is a real
    # installed dependency (priority 2) while extraction is source reuse (4)
    # and generated code is the last resort (6).
    "package": 2,
    "extract": 4,
    "adapt_pattern": 5,
    "generate": 6,
}

REUSE_MODES = frozenset({"hosted_api", "sdk", "package", "service", "source"})


def _env_prefix(module_id: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9]+", "_", module_id).strip("_").upper()
    return cleaned or "MODULE"


def _slug(value: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return cleaned or "upstream"


def _env(name: str, description: str, *, required: bool = True, secret: bool = False) -> dict[str, Any]:
    return {
        "name": name,
        "required": required,
        "description": description,
        "secret": secret,
    }


def _evaluation_url(evaluation: Any | None) -> str | None:
    if evaluation is None:
        return None
    evidence = getattr(evaluation, "evidence", None) or {}
    url = evidence.get("url") if isinstance(evidence, Mapping) else None
    return str(url) if url else None


def _surface_evidence(evaluation: Any | None, kind: str | None) -> list[str]:
    evidence: list[str] = []
    if evaluation is None or kind is None:
        return evidence
    rows = (evaluation.evidence or {}).get("integration_surfaces") or []
    for row in rows:
        if not isinstance(row, Mapping) or row.get("kind") != kind:
            continue
        for item in row.get("evidence") or []:
            text = str(item).strip()
            if text and text not in evidence:
                evidence.append(text)
    return evidence[:4]


def _choice(evaluation: Any | None) -> dict[str, Any] | None:
    if evaluation is None:
        return None
    choice = (evaluation.evidence or {}).get("recommended_integration")
    if not isinstance(choice, Mapping) or not choice.get("kind"):
        return None
    return dict(choice)


def _declared_strategy(module: Module) -> str:
    return str(module.composition_strategy)


def _strategy_for_mode(mode: str, declared: str) -> str:
    if mode in {"package", "sdk"}:
        return "package"
    if mode in {"hosted_api", "service"}:
        # A generated typed HTTP client is the only glue; upstream behaviour
        # is consumed through its documented contract.
        return "adapt_pattern"
    if mode == "source":
        return "extract"
    return declared


def _adopt(choice: Mapping[str, Any] | None, declared: str) -> bool:
    """Whether the evaluated surface outranks (or matches) the declared tier."""
    if choice is None:
        return False
    try:
        surface_priority = int(choice.get("priority") or 6)
    except (TypeError, ValueError):
        surface_priority = 6
    declared_priority = DECLARED_PRIORITY.get(declared, 6)
    if surface_priority < declared_priority:
        return True
    # Equal priority means both plans reuse the same tier (e.g. a declared
    # package vs a package/SDK surface); adopting the concrete dependency spec
    # adds the contract without weakening the plan.
    return surface_priority == declared_priority and choosable(choice)


def choosable(choice: Mapping[str, Any]) -> bool:
    return str(choice.get("kind") or "") in REUSE_MODES


def plan_module_integration(
    module: Module,
    evaluation: Any | None,
    *,
    repository_url: str | None = None,
    license_spdx: str | None = None,
) -> dict[str, Any]:
    """Build the reuse plan for one module (no DB writes)."""
    declared = _declared_strategy(module)
    choice = _choice(evaluation)
    mode = str(choice.get("mode") or "none") if choice else "none"
    if choice and mode not in REUSE_MODES:
        mode = "none"

    if choice is None or not choosable(choice):
        if declared == "package" and module.package_dependencies:
            reason = (
                "The declared installable package dependencies outrank every inspected "
                "candidate surface; keep the package composition."
            )
        elif declared in {"extract", "adapt_pattern"}:
            reason = (
                "No eligible candidate exposed a hosted API, SDK/package, deployable "
                "service or reusable source, so generation is the only remaining option."
            )
        else:
            reason = (
                "No eligible candidate exposed a reusable surface; generation is the "
                "recorded reason for this module."
            )
        strategy = "package" if declared == "package" and module.package_dependencies else "generate"
        integration: dict[str, Any] = {
            "mode": "none",
            "priority": 6,
            "repository_url": repository_url or _evaluation_url(evaluation),
            "repository_id": getattr(evaluation, "repository_id", None) if evaluation else None,
            "license_spdx": license_spdx,
            "attribution_required": False,
            "reason": reason,
            "evidence": _surface_evidence(evaluation, None),
            "generated_reason": reason,
        }
        return {
            "module_id": module.id,
            "mode": "none",
            "priority": 6,
            "strategy": strategy,
            "dependency": None,
            "reason": reason,
            "integration": {key: value for key, value in integration.items() if value is not None},
        }

    surface_kind = str(choice.get("kind"))
    if not _adopt(choice, declared):
        reason = (
            f"The declared {declared.replace('_', ' ')} composition outranks this "
            f"candidate's {surface_kind.replace('_', ' ')} surface; keep the declared plan."
        )
        integration = {
            "mode": "none",
            "priority": 6,
            "repository_url": repository_url or _evaluation_url(evaluation),
            "repository_id": getattr(evaluation, "repository_id", None) if evaluation else None,
            "license_spdx": license_spdx,
            "attribution_required": False,
            "reason": reason,
            "evidence": _surface_evidence(evaluation, surface_kind),
            "generated_reason": reason,
        }
        return {
            "module_id": module.id,
            "mode": "none",
            "priority": 6,
            "strategy": declared,
            "dependency": None,
            "reason": reason,
            "integration": {key: value for key, value in integration.items() if value is not None},
        }

    detail = dict(choice.get("detail") or {})
    strategy = _strategy_for_mode(mode, declared)
    prefix = _env_prefix(module.id)
    upstream = str(repository_url or _evaluation_url(evaluation) or "")
    integration = {
        "mode": mode,
        "priority": int(choice.get("priority") or 6),
        "repository_url": upstream or None,
        "repository_id": getattr(evaluation, "repository_id", None) if evaluation else None,
        "license_spdx": license_spdx,
        "auth": "none",
        "env_vars": [],
        "service": {},
        "attribution_required": True,
        "reason": str(choice.get("rationale") or ""),
        "evidence": _surface_evidence(evaluation, surface_kind),
        "dependency_name": None,
        "dependency_version": None,
        "base_url": None,
        "generated_reason": None,
    }

    if mode in {"package", "sdk"}:
        package = str(detail.get("package") or "").strip()
        integration["dependency_name"] = package or None
        integration["dependency_version"] = str(detail.get("version") or "latest")
        integration["auth"] = "none"
    elif mode == "hosted_api":
        base_urls = [str(item).rstrip("/") for item in (detail.get("base_urls") or []) if item]
        base_url = base_urls[0] if base_urls else None
        requires_credentials = bool(choice.get("requires_credentials"))
        integration["base_url"] = base_url
        integration["auth"] = "bearer" if requires_credentials else "none"
        integration["env_vars"] = [
            _env(
                f"{prefix}_API_BASE_URL",
                f"Base URL of the upstream {upstream or 'hosted API'} contract.",
                required=not base_url,
            ),
            _env(
                f"{prefix}_API_KEY",
                f"Credential for the upstream {upstream or 'hosted API'}.",
                required=requires_credentials,
                secret=True,
            ),
        ]
    elif mode == "service":
        definition = ""
        for key in ("service_files", "server_entries"):
            values = [str(item) for item in (detail.get(key) or []) if item]
            if values:
                definition = values[0]
                break
        integration["auth"] = "bearer"
        integration["env_vars"] = [
            _env(
                f"{prefix}_SERVICE_URL",
                f"Base URL of the deployed upstream service ({upstream or 'service'}).",
            ),
            _env(
                f"{prefix}_SERVICE_TOKEN",
                "Optional bearer token for the deployed upstream service.",
                required=False,
                secret=True,
            ),
        ]
        integration["service"] = {
            "upstream_url": upstream,
            "deployment": "container",
            "health_path": "/health",
            **({"definition": definition} if definition else {}),
        }
    elif mode == "source":
        integration["auth"] = "none"

    integration["dependency_name"] = integration.get("dependency_name")
    dependency = None
    if mode in {"package", "sdk"}:
        name = str(integration.get("dependency_name") or "").strip()
        if name:
            dependency = {
                "name": name,
                "version": str(integration.get("dependency_version") or "latest"),
            }
    return {
        "module_id": module.id,
        "mode": mode,
        "priority": integration["priority"],
        "strategy": strategy,
        "dependency": dependency,
        "reason": integration["reason"],
        "integration": {
            key: value
            for key, value in integration.items()
            if value not in (None, [], {})
        },
    }


def apply_reuse_plans(
    document: dict[str, Any], plans: Mapping[str, Mapping[str, Any]]
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Return a new blueprint document with reuse plans applied, plus changes."""
    updated = {**document, "modules": []}
    changes: list[dict[str, Any]] = []
    for raw_module in document.get("modules") or []:
        module = dict(raw_module)
        plan = plans.get(str(module.get("id")))
        if not plan:
            updated["modules"].append(module)
            continue
        strategy = str(plan.get("strategy") or module.get("composition_strategy"))
        integration = dict(plan.get("integration") or {})
        dependencies = [str(item) for item in (module.get("package_dependencies") or [])]
        dependency = plan.get("dependency")
        if strategy == "package" and isinstance(dependency, Mapping):
            name = str(dependency.get("name") or "").strip()
            if name and name not in dependencies:
                dependencies.append(name)
        if strategy != "package" and isinstance(dependency, Mapping):
            name = str(dependency.get("name") or "").strip()
            # A dependency only added by the reuse plan must not linger when the
            # plan keeps a non-package strategy.
            if name and name not in {str(item) for item in (raw_module.get("package_dependencies") or [])}:
                dependencies = [item for item in dependencies if item != name]
        before = {
            "composition_strategy": str(module.get("composition_strategy") or ""),
            "package_dependencies": sorted(str(item) for item in (module.get("package_dependencies") or [])),
            "integration": module.get("integration"),
        }
        module["composition_strategy"] = strategy
        module["package_dependencies"] = dependencies
        if integration:
            module["integration"] = integration
        after = {
            "composition_strategy": strategy,
            "package_dependencies": sorted(dependencies),
            "integration": module.get("integration"),
        }
        if before != after:
            changes.append(
                {
                    "module_id": module.get("id"),
                    "from_strategy": before["composition_strategy"],
                    "to_strategy": strategy,
                    "mode": plan.get("mode"),
                    "priority": plan.get("priority"),
                    "reason": plan.get("reason"),
                }
            )
        updated["modules"].append(module)
    return updated, changes
