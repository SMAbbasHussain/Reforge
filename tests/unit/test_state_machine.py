"""Phase 1 gate: invalid state transitions fail loudly."""

from __future__ import annotations

import pytest
from reforge_api.domain.enums import BuildStatus, ProjectStatus
from reforge_api.domain.state_machine import (
    assert_build_transition,
    assert_project_transition,
    can_transition_project,
)
from reforge_api.shared.errors import Conflict


def test_happy_path_project_flow():
    sequence = [
        ProjectStatus.DRAFT,
        ProjectStatus.PLANNING,
        ProjectStatus.AWAITING_APPROVAL,
        ProjectStatus.APPROVED,
        ProjectStatus.BUILDING,
        ProjectStatus.TESTING,
        ProjectStatus.COMPLETED,
    ]
    for current, target in zip(sequence, sequence[1:], strict=False):
        assert_project_transition(current, target)


def test_approved_cannot_jump_straight_to_completed():
    assert not can_transition_project(ProjectStatus.APPROVED, ProjectStatus.COMPLETED)
    with pytest.raises(Conflict):
        assert_project_transition(ProjectStatus.APPROVED, ProjectStatus.COMPLETED)


def test_archived_is_terminal():
    with pytest.raises(Conflict):
        assert_project_transition(ProjectStatus.ARCHIVED, ProjectStatus.PLANNING)


def test_build_cannot_complete_from_pending():
    with pytest.raises(Conflict):
        assert_build_transition(BuildStatus.PENDING, BuildStatus.COMPLETED)
    assert_build_transition(BuildStatus.RUNNING, BuildStatus.COMPLETED)
    assert_build_transition(BuildStatus.PAUSED, BuildStatus.RUNNING)
