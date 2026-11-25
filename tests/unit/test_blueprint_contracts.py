"""Phase 2 gate: blueprint schema, validation and versioning semantics."""

from __future__ import annotations

import pytest
from reforge_blueprint_schema import (
    BlueprintValidationError,
    diff_blueprints,
    generate_typescript,
    topological_order,
    validate_blueprint,
)

from tests.support import blueprint_document, module


def test_valid_blueprint_is_typed_and_ordered():
    blueprint = validate_blueprint(blueprint_document())
    assert blueprint.project.name == "Example Messenger"
    assert topological_order(blueprint) == ["authentication", "messaging"]


def test_cycle_is_rejected_with_the_path():
    document = blueprint_document(
        dependencies=[
            {"source_module_id": "authentication", "target_module_id": "messaging"},
            {"source_module_id": "messaging", "target_module_id": "authentication"},
        ]
    )
    with pytest.raises(BlueprintValidationError) as excinfo:
        validate_blueprint(document)
    assert "cycle" in str(excinfo.value)
    assert "authentication" in str(excinfo.value)


def test_unknown_module_reference_is_rejected():
    document = blueprint_document(
        dependencies=[{"source_module_id": "messaging", "target_module_id": "billing"}]
    )
    with pytest.raises(BlueprintValidationError) as excinfo:
        validate_blueprint(document)
    assert "unknown module: billing" in str(excinfo.value)


def test_duplicate_module_ids_are_rejected():
    document = blueprint_document(
        modules=[module("core", "Core"), module("core", "Core again")], dependencies=[]
    )
    with pytest.raises(BlueprintValidationError) as excinfo:
        validate_blueprint(document)
    assert "duplicate module id" in str(excinfo.value)


def test_extra_fields_are_forbidden():
    document = blueprint_document()
    document["surprise"] = True
    with pytest.raises(BlueprintValidationError):
        validate_blueprint(document)


def test_added_module_is_a_material_change():
    first = validate_blueprint(blueprint_document())
    second = validate_blueprint(
        blueprint_document(
            modules=[
                module("authentication", "Authentication", provides=["AuthenticatedUser"]),
                module("messaging", "Messaging", provides=["MessageService"]),
                module("billing", "Billing", provides=["BillingService"]),
            ],
            dependencies=[
                {"source_module_id": "messaging", "target_module_id": "authentication"}
            ],
        )
    )
    diff = diff_blueprints(first, second)
    assert diff.material
    assert "modules" in diff.changed_sections


def test_open_question_change_is_not_material():
    first = validate_blueprint(blueprint_document())
    document = blueprint_document()
    document["open_questions"] = [{"id": "oq-1", "question": "Which platforms?", "blocking": False}]
    second = validate_blueprint(document)
    assert not diff_blueprints(first, second).material


def test_typescript_types_are_generated():
    generated = generate_typescript()
    assert "export type Blueprint" in generated
    assert "export type Module" in generated
