"""Blueprint validation: schema shape, reference integrity and dependency cycles (docs 5.5, 6.4)."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from pydantic import ValidationError

from reforge_blueprint_schema.models import Blueprint, CompositionStrategy


class BlueprintValidationError(ValueError):
    """Raised when a blueprint document is not usable as a source of truth."""

    def __init__(self, errors: list[str]) -> None:
        self.errors = errors
        super().__init__("; ".join(errors))


def _structural_errors(blueprint: Blueprint) -> list[str]:
    errors: list[str] = []
    module_ids = blueprint.module_ids()
    duplicates = {mid for mid in module_ids if module_ids.count(mid) > 1}
    for dup in sorted(duplicates):
        errors.append(f"duplicate module id: {dup}")

    known = set(module_ids)
    for dep in blueprint.module_dependencies:
        if dep.source_module_id not in known:
            errors.append(f"dependency source references unknown module: {dep.source_module_id}")
        if dep.target_module_id not in known:
            errors.append(f"dependency target references unknown module: {dep.target_module_id}")
        if dep.source_module_id == dep.target_module_id:
            errors.append(f"module depends on itself: {dep.source_module_id}")

    requirement_ids = [req.id for req in blueprint.requirements]
    for req_id in sorted({rid for rid in requirement_ids if requirement_ids.count(rid) > 1}):
        errors.append(f"duplicate requirement id: {req_id}")

    if not blueprint.project.name.strip():
        errors.append("project.name must not be empty")
    if not module_ids:
        errors.append("blueprint must declare at least one module")

    for module in blueprint.modules:
        if module.composition_strategy not in {strategy.value for strategy in CompositionStrategy}:
            errors.append(
                f"module {module.id} has unknown composition_strategy: {module.composition_strategy}"
            )
        if (
            module.composition_strategy == CompositionStrategy.PACKAGE.value
            and not module.package_dependencies
        ):
            errors.append(
                f"module {module.id} uses the package strategy but declares no package_dependencies"
            )

    chassis = blueprint.target_chassis
    if chassis.framework not in chassis.allowed_http_frameworks:
        errors.append(
            f"target_chassis.framework {chassis.framework} is not in allowed_http_frameworks"
        )
    if chassis.orm not in chassis.allowed_orms:
        errors.append(f"target_chassis.orm {chassis.orm} is not in allowed_orms")
    if chassis.styling not in chassis.allowed_css_frameworks:
        errors.append(
            f"target_chassis.styling {chassis.styling} is not in allowed_css_frameworks"
        )

    entity_names = [entity.name for entity in blueprint.canonical_schema.entities]
    for duplicate in sorted({name for name in entity_names if entity_names.count(name) > 1}):
        errors.append(f"duplicate canonical entity: {duplicate}")
    for entity in blueprint.canonical_schema.entities:
        field_names = [field.name for field in entity.fields]
        for duplicate in sorted({name for name in field_names if field_names.count(name) > 1}):
            errors.append(f"duplicate field {duplicate} on canonical entity {entity.name}")
        if not entity.fields:
            errors.append(f"canonical entity {entity.name} declares no fields")
    ports = [entity.repository_interface for entity in blueprint.canonical_schema.entities]
    for duplicate in sorted({name for name in ports if ports.count(name) > 1}):
        errors.append(f"duplicate repository port: {duplicate}")
    return errors


def cycle_path(blueprint: Blueprint) -> list[str] | None:
    """Return one dependency cycle as an ordered path, or None when acyclic."""
    graph: dict[str, list[str]] = defaultdict(list)
    for dep in blueprint.module_dependencies:
        if dep.is_optional:
            continue
        graph[dep.source_module_id].append(dep.target_module_id)

    WHITE, GREY, BLACK = 0, 1, 2
    colour: dict[str, int] = {module: WHITE for module in blueprint.module_ids()}
    stack: list[str] = []

    def visit(node: str) -> list[str] | None:
        colour[node] = GREY
        stack.append(node)
        for neighbour in graph.get(node, []):
            if neighbour not in colour:
                continue
            if colour[neighbour] == GREY:
                start = stack.index(neighbour)
                return [*stack[start:], neighbour]
            if colour[neighbour] == WHITE:
                found = visit(neighbour)
                if found:
                    return found
        stack.pop()
        colour[node] = BLACK
        return None

    for module in list(colour):
        if colour[module] == WHITE:
            found = visit(module)
            if found:
                return found
    return None


def topological_order(blueprint: Blueprint) -> list[str]:
    """Dependency-first ordering used by integration (docs 12.5) and UI graphs."""
    cycle = cycle_path(blueprint)
    if cycle:
        raise BlueprintValidationError([f"module dependency cycle: {' -> '.join(cycle)}"])

    deps: dict[str, set[str]] = {module: set() for module in blueprint.module_ids()}
    for dep in blueprint.module_dependencies:
        if not dep.is_optional:
            deps[dep.source_module_id].add(dep.target_module_id)

    ordered: list[str] = []
    remaining = {module: set(targets) for module, targets in deps.items()}
    while remaining:
        ready = sorted(module for module, targets in remaining.items() if not targets)
        if not ready:
            raise BlueprintValidationError(["module dependency graph cannot be ordered"])
        for module in ready:
            ordered.append(module)
            remaining.pop(module)
        for targets in remaining.values():
            targets.difference_update(ready)
    return ordered


def validate_blueprint(document: dict[str, Any] | Blueprint) -> Blueprint:
    """Validate a raw blueprint document and return the typed model."""
    if isinstance(document, Blueprint):
        return document
    try:
        blueprint = Blueprint.model_validate(document)
    except ValidationError as exc:
        errors = [
            f"{'.'.join(str(part) for part in error['loc'])}: {error['msg']}"
            for error in exc.errors()
        ]
        raise BlueprintValidationError(errors) from exc

    errors = _structural_errors(blueprint)
    cycle = cycle_path(blueprint)
    if cycle:
        errors.append(f"module dependency cycle: {' -> '.join(cycle)}")
    if errors:
        raise BlueprintValidationError(errors)
    return blueprint
