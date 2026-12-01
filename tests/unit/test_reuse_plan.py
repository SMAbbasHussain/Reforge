"""Unit gate: reuse planning always records a surface or a generation reason."""

from __future__ import annotations

from types import SimpleNamespace

from reforge_api.discovery.reuse_plan import apply_reuse_plans, plan_module_integration
from reforge_blueprint_schema import Module


def _module(strategy: str, **kwargs) -> Module:
    return Module(id="authentication", name="Authentication", composition_strategy=strategy, **kwargs)


def _evaluation(choice: dict | None, *, repository_id: str = "repo_1") -> SimpleNamespace:
    return SimpleNamespace(
        repository_id=repository_id,
        evidence={
            "url": "https://example.invalid/auth",
            "recommended_integration": choice,
            "integration_surfaces": [
                {
                    "kind": (choice or {}).get("kind"),
                    "evidence": ["fixture evidence"],
                }
            ]
            if choice
            else [],
        },
    )


def test_no_surface_records_an_explicit_generation_reason() -> None:
    plan = plan_module_integration(_module("generate"), _evaluation(None))
    assert plan["mode"] == "none"
    assert plan["strategy"] == "generate"
    assert plan["integration"]["generated_reason"]
    assert "generation" in plan["integration"]["generated_reason"].lower()


def test_extract_without_reusable_source_becomes_recorded_generation() -> None:
    plan = plan_module_integration(_module("extract"), _evaluation(None))
    assert plan["mode"] == "none"
    assert plan["strategy"] == "generate"
    assert plan["integration"]["generated_reason"]


def test_declared_package_dependencies_outrank_a_source_only_candidate() -> None:
    source_choice = {
        "kind": "source",
        "mode": "source",
        "strategy": "extract",
        "priority": 4,
        "rationale": "reuse source",
        "detail": {},
    }
    module = _module("package", package_dependencies=["left-pad"])
    plan = plan_module_integration(module, _evaluation(source_choice))
    assert plan["mode"] == "none"
    assert plan["strategy"] == "package"
    assert "outrank" in plan["integration"]["generated_reason"]


def test_hosted_api_contract_carries_base_url_and_auth_env() -> None:
    choice = {
        "kind": "hosted_api",
        "mode": "hosted_api",
        "strategy": "adapt_pattern",
        "priority": 1,
        "rationale": "consume the API",
        "requires_credentials": True,
        "detail": {"base_urls": ["https://api.example.invalid/v1/"], "spec_paths": ["openapi.yaml"]},
    }
    plan = plan_module_integration(_module("generate"), _evaluation(choice))
    integration = plan["integration"]
    assert plan["strategy"] == "adapt_pattern"
    assert integration["base_url"] == "https://api.example.invalid/v1"
    assert integration["auth"] == "bearer"
    names = {item["name"] for item in integration["env_vars"]}
    assert names == {"AUTHENTICATION_API_BASE_URL", "AUTHENTICATION_API_KEY"}


def test_apply_reuse_plans_upgrades_only_the_targeted_module() -> None:
    document = {
        "modules": [
            {
                "id": "authentication",
                "name": "Authentication",
                "composition_strategy": "extract",
                "package_dependencies": [],
            },
            {
                "id": "messaging",
                "name": "Messaging",
                "composition_strategy": "generate",
                "package_dependencies": [],
            },
        ]
    }
    plans = {
        "authentication": {
            "module_id": "authentication",
            "mode": "package",
            "priority": 2,
            "strategy": "package",
            "dependency": {"name": "@acme/auth", "version": "1.0.0"},
            "reason": "install the package",
            "integration": {
                "mode": "package",
                "repository_url": "https://example.invalid/auth",
                "dependency_name": "@acme/auth",
                "dependency_version": "1.0.0",
                "attribution_required": True,
            },
        }
    }
    updated, changes = apply_reuse_plans(document, plans)
    auth = updated["modules"][0]
    assert auth["composition_strategy"] == "package"
    assert auth["package_dependencies"] == ["@acme/auth"]
    assert auth["integration"]["mode"] == "package"
    assert updated["modules"][1] == document["modules"][1]
    assert [change["module_id"] for change in changes] == ["authentication"]
