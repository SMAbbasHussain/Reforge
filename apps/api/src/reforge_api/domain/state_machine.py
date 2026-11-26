"""Project and build state machines (docs 5.2, 20.4)."""

from __future__ import annotations

from reforge_api.domain.enums import BuildStatus, ProjectStatus
from reforge_api.shared.errors import Conflict

PROJECT_TRANSITIONS: dict[ProjectStatus, set[ProjectStatus]] = {
    ProjectStatus.DRAFT: {ProjectStatus.PLANNING, ProjectStatus.CANCELLED, ProjectStatus.ARCHIVED},
    ProjectStatus.PLANNING: {
        ProjectStatus.DRAFT,
        ProjectStatus.AWAITING_APPROVAL,
        ProjectStatus.FAILED,
        ProjectStatus.CANCELLED,
    },
    ProjectStatus.AWAITING_APPROVAL: {
        ProjectStatus.PLANNING,
        ProjectStatus.APPROVED,
        ProjectStatus.CANCELLED,
        ProjectStatus.DRAFT,
    },
    ProjectStatus.APPROVED: {
        ProjectStatus.BUILDING,
        ProjectStatus.PLANNING,
        ProjectStatus.CANCELLED,
        ProjectStatus.ARCHIVED,
    },
    ProjectStatus.BUILDING: {ProjectStatus.TESTING, ProjectStatus.FAILED, ProjectStatus.CANCELLED},
    ProjectStatus.TESTING: {
        ProjectStatus.COMPLETED,
        ProjectStatus.FAILED,
        ProjectStatus.BUILDING,
        ProjectStatus.CANCELLED,
    },
    ProjectStatus.COMPLETED: {ProjectStatus.ARCHIVED, ProjectStatus.BUILDING},
    ProjectStatus.FAILED: {
        ProjectStatus.PLANNING,
        ProjectStatus.APPROVED,
        ProjectStatus.BUILDING,
        ProjectStatus.CANCELLED,
        ProjectStatus.ARCHIVED,
    },
    ProjectStatus.CANCELLED: {ProjectStatus.DRAFT, ProjectStatus.ARCHIVED},
    ProjectStatus.ARCHIVED: set(),
}

BUILD_TRANSITIONS: dict[BuildStatus, set[BuildStatus]] = {
    BuildStatus.PENDING: {BuildStatus.RUNNING, BuildStatus.CANCELLED, BuildStatus.FAILED},
    BuildStatus.RUNNING: {
        BuildStatus.PAUSED,
        BuildStatus.CANCELLED,
        BuildStatus.COMPLETED,
        BuildStatus.FAILED,
    },
    BuildStatus.PAUSED: {BuildStatus.RUNNING, BuildStatus.CANCELLED, BuildStatus.FAILED},
    BuildStatus.CANCELLED: set(),
    BuildStatus.FAILED: {BuildStatus.RUNNING},
    BuildStatus.COMPLETED: set(),
}


def can_transition_project(current: ProjectStatus | str, target: ProjectStatus | str) -> bool:
    current_status = ProjectStatus(current)
    target_status = ProjectStatus(target)
    return target_status in PROJECT_TRANSITIONS[current_status]


def assert_project_transition(current: ProjectStatus | str, target: ProjectStatus | str) -> None:
    if not can_transition_project(current, target):
        raise Conflict(
            f"project cannot move from {ProjectStatus(current).value} to {ProjectStatus(target).value}",
            details={"from": ProjectStatus(current).value, "to": ProjectStatus(target).value},
        )


def can_transition_build(current: BuildStatus | str, target: BuildStatus | str) -> bool:
    return BuildStatus(target) in BUILD_TRANSITIONS[BuildStatus(current)]


def assert_build_transition(current: BuildStatus | str, target: BuildStatus | str) -> None:
    if not can_transition_build(current, target):
        raise Conflict(
            f"build cannot move from {BuildStatus(current).value} to {BuildStatus(target).value}"
        )
