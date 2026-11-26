"""Event types from docs section 18."""

from __future__ import annotations

from enum import StrEnum

EVENT_SCHEMA_VERSION = "1.0"


class EventType(StrEnum):
    PROJECT_CREATED = "project.created"
    PROJECT_UPDATED = "project.updated"
    PROJECT_STATUS_CHANGED = "project.status_changed"
    PLANNING_STARTED = "planning.started"
    PLANNING_NODE_COMPLETED = "planning.node_completed"
    PLANNING_COMPLETED = "planning.completed"
    REQUIREMENTS_UPDATED = "requirements.updated"
    MODULE_DECOMPOSED = "module.decomposed"
    BLUEPRINT_GENERATED = "blueprint.generated"
    BLUEPRINT_EDITED = "blueprint.edited"
    REPOSITORY_SEARCH_STARTED = "repository.search.started"
    REPOSITORY_CANDIDATE_FOUND = "repository.candidate.found"
    REPOSITORY_CLONED = "repository.cloned"
    REPOSITORY_ANALYSIS_COMPLETED = "repository.analysis.completed"
    CANDIDATE_SELECTED = "candidate.selected"
    APPROVAL_REQUESTED = "approval.requested"
    APPROVAL_GRANTED = "approval.granted"
    APPROVAL_REJECTED = "approval.rejected"
    BUILD_STARTED = "build.started"
    BUILD_STAGE_STARTED = "build.stage_started"
    BUILD_STAGE_COMPLETED = "build.stage_completed"
    BUILD_PAUSED = "build.paused"
    BUILD_RESUMED = "build.resumed"
    BUILD_CANCELLED = "build.cancelled"
    EXTRACTION_PLANNED = "extraction.planned"
    SOURCE_EXTRACTED = "source.extracted"
    MODULE_INTEGRATED = "module.integrated"
    TEST_STARTED = "test.started"
    TEST_FAILED = "test.failed"
    TEST_PASSED = "test.passed"
    BUILD_COMPLETED = "build.completed"
    BUILD_FAILED = "build.failed"
    ARTIFACT_CREATED = "artifact.created"
