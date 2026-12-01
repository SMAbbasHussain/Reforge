"""Immutable blueprint versioning and material-change detection (docs 15.4)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from reforge_blueprint_schema.models import Blueprint, Module


def _module_fingerprint(module: Module) -> dict[str, Any]:
    return {
        "name": module.name,
        "responsibilities": sorted(module.responsibilities),
        "functional_requirements": sorted(module.functional_requirements),
        "technology_constraints": sorted(module.technology_constraints),
        "provides": sorted(module.provides),
        "requires": sorted(module.requires),
        "composition_strategy": module.composition_strategy,
        "package_dependencies": sorted(module.package_dependencies),
        "integration": (
            module.integration.model_dump(mode="json") if module.integration else None
        ),
        "status": module.status,
    }


@dataclass
class BlueprintDiff:
    changed_sections: list[str] = field(default_factory=list)
    details: dict[str, Any] = field(default_factory=dict)

    @property
    def material(self) -> bool:
        return any(
            section
            in {
                "project.targets",
                "project.constraints",
                "requirements",
                "modules",
                "module_dependencies",
                "architecture.stack",
                "architecture.data_models",
                "target_license",
                "target_chassis",
                "canonical_schema",
            }
            for section in self.changed_sections
        )

    def as_dict(self) -> dict[str, Any]:
        return {"material": self.material, "changed_sections": self.changed_sections, "details": self.details}


def diff_blueprints(previous: Blueprint | None, current: Blueprint) -> BlueprintDiff:
    """Compare two blueprint versions and classify the change surface."""
    diff = BlueprintDiff()
    if previous is None:
        diff.changed_sections.append("initial")
        diff.details["modules_added"] = current.module_ids()
        return diff

    if sorted(previous.project.targets) != sorted(current.project.targets):
        diff.changed_sections.append("project.targets")
        diff.details["targets"] = {"before": previous.project.targets, "after": current.project.targets}

    if previous.project.constraints != current.project.constraints:
        diff.changed_sections.append("project.constraints")
        diff.details["constraints"] = {
            "before": previous.project.constraints,
            "after": current.project.constraints,
        }

    before_reqs = {req.id: req.model_dump(mode="json") for req in previous.requirements}
    after_reqs = {req.id: req.model_dump(mode="json") for req in current.requirements}
    if before_reqs != after_reqs:
        diff.changed_sections.append("requirements")
        diff.details["requirements"] = {
            "added": sorted(set(after_reqs) - set(before_reqs)),
            "removed": sorted(set(before_reqs) - set(after_reqs)),
            "changed": sorted(
                rid for rid in set(before_reqs) & set(after_reqs) if before_reqs[rid] != after_reqs[rid]
            ),
        }

    before_modules = {module.id: _module_fingerprint(module) for module in previous.modules}
    after_modules = {module.id: _module_fingerprint(module) for module in current.modules}
    if before_modules != after_modules:
        diff.changed_sections.append("modules")
        diff.details["modules"] = {
            "added": sorted(set(after_modules) - set(before_modules)),
            "removed": sorted(set(before_modules) - set(after_modules)),
            "changed": sorted(
                mid
                for mid in set(before_modules) & set(after_modules)
                if before_modules[mid] != after_modules[mid]
            ),
        }

    before_deps = sorted(
        (
            dep.source_module_id,
            dep.target_module_id,
            dep.dependency_type,
            dep.is_optional,
        )
        for dep in previous.module_dependencies
    )
    after_deps = sorted(
        (
            dep.source_module_id,
            dep.target_module_id,
            dep.dependency_type,
            dep.is_optional,
        )
        for dep in current.module_dependencies
    )
    if before_deps != after_deps:
        diff.changed_sections.append("module_dependencies")
        diff.details["module_dependencies"] = {"before": before_deps, "after": after_deps}

    if previous.architecture.stack != current.architecture.stack:
        diff.changed_sections.append("architecture.stack")
        diff.details["stack"] = {
            "before": previous.architecture.stack,
            "after": current.architecture.stack,
        }

    if sorted(previous.architecture.data_models) != sorted(current.architecture.data_models):
        diff.changed_sections.append("architecture.data_models")
        diff.details["data_models"] = {
            "before": previous.architecture.data_models,
            "after": current.architecture.data_models,
        }

    if previous.target_license != current.target_license:
        diff.changed_sections.append("target_license")
        diff.details["target_license"] = {
            "before": previous.target_license,
            "after": current.target_license,
        }

    if previous.target_chassis != current.target_chassis:
        diff.changed_sections.append("target_chassis")
        diff.details["target_chassis"] = {
            "before": previous.target_chassis.model_dump(mode="json"),
            "after": current.target_chassis.model_dump(mode="json"),
        }

    if previous.canonical_schema != current.canonical_schema:
        diff.changed_sections.append("canonical_schema")
        diff.details["canonical_schema"] = {
            "before": previous.canonical_schema.model_dump(mode="json"),
            "after": current.canonical_schema.model_dump(mode="json"),
        }

    if [risk.model_dump(mode="json") for risk in previous.risks] != [
        risk.model_dump(mode="json") for risk in current.risks
    ]:
        diff.changed_sections.append("risks")

    return diff


def is_material(previous: Blueprint | None, current: Blueprint) -> bool:
    return diff_blueprints(previous, current).material
