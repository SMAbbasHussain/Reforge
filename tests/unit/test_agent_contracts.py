"""Consolidated agent topology contracts (ADR 0008)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError
from reforge_api.agents.contracts import (
    AGENT_CONTRACTS,
    PIPELINE_CONTRACTS,
    PIPELINE_IO,
    AgentRole,
    PipelineStage,
    PlannerInput,
    PlannerOutput,
    ResearcherInput,
    ResearcherOutput,
    parse_agent_input,
    parse_agent_output,
)


def test_exactly_four_agent_roles_are_contracted():
    assert {role.value for role in AgentRole} == {
        "planner",
        "researcher",
        "integrator",
        "reviewer",
    }
    assert set(AGENT_CONTRACTS) == set(AgentRole)


def test_planner_contract_round_trips_and_forbids_extra_fields():
    invocation = PlannerInput(
        project_id="prj_1",
        objective="Plan the messenger",
        idea="Build a messenger",
        target_license="MIT",
    )
    assert invocation.budget.max_tool_calls > 0
    output = parse_agent_output(
        "planner",
        {
            "blueprint": {"schema_version": "1.1"},
            "open_questions": [],
            "confidence": 0.8,
        },
    )
    assert isinstance(output, PlannerOutput)
    with pytest.raises(ValidationError):
        PlannerOutput.model_validate({"blueprint": {}, "unexpected": True})


def test_researcher_output_requires_chassis_alignment_evidence():
    output = ResearcherOutput.model_validate(
        {
            "candidates": [
                {
                    "repository_id": "repo_1",
                    "total": 0.8,
                    "chassis_alignment": 1.0,
                    "tier_reached": 4,
                    "clone_approved": True,
                    "license_allowed": True,
                }
            ],
            "recommended_repository_id": "repo_1",
            "requires_approval": False,
            "funnel": {"clone_finalist": 1},
        }
    )
    assert output.candidates[0].chassis_alignment == 1.0
    with pytest.raises(ValidationError):
        ResearcherOutput.model_validate(
            {"candidates": [{"repository_id": "repo_1", "total": 1.5}]}
        )


def test_researcher_input_carries_funnel_budgets():
    invocation = parse_agent_input(
        AgentRole.RESEARCHER,
        {
            "project_id": "prj_1",
            "objective": "Find auth",
            "module": {"id": "authentication"},
            "max_queries": 6,
            "max_api_inspections": 12,
            "max_clones_per_module": 1,
        },
    )
    assert isinstance(invocation, ResearcherInput)
    assert invocation.max_clones_per_module == 1


def test_deterministic_pipeline_stages_never_use_an_llm():
    assert set(PIPELINE_CONTRACTS) == set(PipelineStage)
    assert all(contract.uses_llm is False for contract in PIPELINE_CONTRACTS.values())
    assert all(contract.idempotent for contract in PIPELINE_CONTRACTS.values())
    assert set(PIPELINE_IO) == set(PipelineStage)


def test_pipeline_stage_io_is_typed_and_rejects_unknown_fields():
    invocation, result = PIPELINE_IO[PipelineStage.LICENSE_SCAN]
    parsed = invocation.model_validate(
        {
            "stage": "license_scan",
            "project_id": "prj_1",
            "payload": {"target_license": "MIT"},
        }
    )
    assert parsed.stage == PipelineStage.LICENSE_SCAN
    assert result.model_validate(
        {"stage": "license_scan", "status": "succeeded", "payload": {"allowed": True}}
    ).status == "succeeded"
    with pytest.raises(ValidationError):
        result.model_validate({"stage": "license_scan", "unexpected": True})
