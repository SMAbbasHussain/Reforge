"""Immutable blueprint versions with structured child rows (docs 5.3-5.5, 15.4)."""

from __future__ import annotations

from typing import Any

from reforge_blueprint_schema import (
    Blueprint,
    BlueprintValidationError,
    diff_blueprints,
    validate_blueprint,
)
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from reforge_api.domain.enums import ProjectStatus
from reforge_api.domain.models import (
    BlueprintVersion,
    ModuleDependency,
    ModuleRecord,
    Project,
    Requirement,
)
from reforge_api.domain.state_machine import can_transition_project
from reforge_api.events.bus import publish
from reforge_api.events.types import EventType
from reforge_api.shared.errors import NotFound, ValidationFailed
from reforge_api.shared.ids import new_id


async def _next_version_number(db: AsyncSession, project_id: str) -> int:
    result = await db.execute(
        select(func.max(BlueprintVersion.version)).where(BlueprintVersion.project_id == project_id)
    )
    current = result.scalar_one_or_none()
    return int(current or 0) + 1


async def get_version(db: AsyncSession, version_id: str) -> BlueprintVersion:
    version = await db.get(BlueprintVersion, version_id)
    if version is None:
        raise NotFound(f"blueprint version {version_id} does not exist")
    return version


async def get_current_version(db: AsyncSession, project: Project) -> BlueprintVersion | None:
    if not project.current_blueprint_version_id:
        return None
    return await db.get(BlueprintVersion, project.current_blueprint_version_id)


def load_document(version: BlueprintVersion) -> Blueprint:
    return validate_blueprint(version.document)


async def list_versions(db: AsyncSession, project_id: str) -> list[BlueprintVersion]:
    statement = (
        select(BlueprintVersion)
        .where(BlueprintVersion.project_id == project_id)
        .order_by(BlueprintVersion.version.desc())
    )
    return list((await db.execute(statement)).scalars().all())


async def _sync_children(
    db: AsyncSession, project: Project, version: BlueprintVersion, blueprint: Blueprint
) -> None:
    for requirement in blueprint.requirements:
        db.add(
            Requirement(
                id=new_id("req"),
                project_id=project.id,
                blueprint_version_id=version.id,
                key=requirement.id,
                type=str(requirement.type),
                statement=requirement.statement,
                priority=requirement.priority,
                acceptance_criteria=[item.model_dump() for item in requirement.acceptance_criteria],
                source=str(requirement.source),
                confidence=requirement.confidence,
                approval_status=str(requirement.approval_status),
            )
        )
    for module in blueprint.modules:
        contract = module.contract
        db.add(
            ModuleRecord(
                id=new_id("mod"),
                blueprint_version_id=version.id,
                key=module.id,
                name=module.name,
                purpose=module.purpose,
                responsibilities=list(module.responsibilities),
                functional_requirements=list(module.functional_requirements),
                non_functional_requirements=list(module.non_functional_requirements),
                technology_constraints=list(module.technology_constraints),
                inputs=dict(contract.inputs) if contract else {},
                outputs=dict(contract.outputs) if contract else {},
                provides=list(module.provides),
                requires=list(module.requires),
                composition_strategy=str(module.composition_strategy),
                package_dependencies=list(module.package_dependencies),
                integration=(
                    module.integration.model_dump(mode="json")
                    if module.integration
                    else {}
                ),
                status=str(module.status),
            )
        )
    for dependency in blueprint.module_dependencies:
        db.add(
            ModuleDependency(
                id=new_id("dep"),
                blueprint_version_id=version.id,
                source_module_id=dependency.source_module_id,
                target_module_id=dependency.target_module_id,
                dependency_type=dependency.dependency_type,
                reason=dependency.reason,
                interface_reference=dependency.interface_reference,
                is_optional=dependency.is_optional,
            )
        )
    await db.flush()


async def create_version(
    db: AsyncSession,
    project: Project,
    *,
    document: dict[str, Any] | Blueprint,
    created_by: str = "agent",
) -> tuple[BlueprintVersion, Blueprint, dict[str, Any]]:
    """Validate, version and persist a blueprint. Existing versions are never mutated."""
    try:
        blueprint = validate_blueprint(
            document.model_dump(mode="json") if isinstance(document, Blueprint) else document
        )
    except BlueprintValidationError as exc:
        raise ValidationFailed("blueprint is invalid", details={"errors": exc.errors}) from exc

    previous_version = await get_current_version(db, project)
    previous = load_document(previous_version) if previous_version else None
    diff = diff_blueprints(previous, blueprint)

    version_number = await _next_version_number(db, project.id)
    serialized = blueprint.model_dump(mode="json")
    version = BlueprintVersion(
        id=new_id("bpv"),
        project_id=project.id,
        version=version_number,
        parent_version_id=previous_version.id if previous_version else None,
        document=serialized,
        schema_version=blueprint.schema_version,
        is_material=diff.material,
        change_summary=diff.as_dict(),
        created_by=created_by,
    )
    db.add(version)
    await db.flush()

    await _sync_children(db, project, version, blueprint)

    project.current_blueprint_version_id = version.id
    # The approved blueprint is the source of truth for the composition policy.
    project.target_license = blueprint.target_license
    project.target_chassis = blueprint.target_chassis.model_dump(mode="json")
    project.canonical_schema = blueprint.canonical_schema.model_dump(mode="json")
    if project.status == ProjectStatus.DRAFT.value:
        project.status = ProjectStatus.PLANNING.value
    if can_transition_project(project.status, ProjectStatus.AWAITING_APPROVAL):
        project.status = ProjectStatus.AWAITING_APPROVAL.value
    await db.flush()

    await publish(
        db,
        project_id=project.id,
        event_type=EventType.BLUEPRINT_EDITED if previous else EventType.BLUEPRINT_GENERATED,
        payload={
            "blueprint_version_id": version.id,
            "version": version.version,
            "material": version.is_material,
            "changed_sections": diff.changed_sections,
            "modules": blueprint.module_ids(),
        },
    )
    return version, blueprint, diff.as_dict()


async def delete_versions_after(db: AsyncSession, project_id: str, version: int) -> None:
    statement = select(BlueprintVersion).where(
        BlueprintVersion.project_id == project_id, BlueprintVersion.version > version
    )
    for row in (await db.execute(statement)).scalars().all():
        await db.execute(delete(ModuleRecord).where(ModuleRecord.blueprint_version_id == row.id))
        await db.execute(
            delete(ModuleDependency).where(ModuleDependency.blueprint_version_id == row.id)
        )
        await db.execute(delete(Requirement).where(Requirement.blueprint_version_id == row.id))
        await db.delete(row)
    await db.flush()
