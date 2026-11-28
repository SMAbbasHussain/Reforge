"""Enumerations for workflow, build and approval state (docs 5.2, 5.14, 13.1)."""

from __future__ import annotations

from enum import StrEnum


class ProjectStatus(StrEnum):
    DRAFT = "draft"
    PLANNING = "planning"
    AWAITING_APPROVAL = "awaiting_approval"
    APPROVED = "approved"
    BUILDING = "building"
    TESTING = "testing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    ARCHIVED = "archived"


class WorkflowKind(StrEnum):
    PLANNING = "planning"
    DISCOVERY = "discovery"
    BUILD = "build"
    TESTING = "testing"
    EXTRACTION = "extraction"
    ANALYSIS = "analysis"


class WorkflowStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class BuildStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    PAUSED = "paused"
    CANCELLED = "cancelled"
    FAILED = "failed"
    COMPLETED = "completed"


class BuildStage(StrEnum):
    BLUEPRINT_VALIDATION = "blueprint_validation"
    CANDIDATE_DISCOVERY = "candidate_discovery"
    REPOSITORY_ACQUISITION = "repository_acquisition"
    REPOSITORY_ANALYSIS = "repository_analysis"
    CANDIDATE_SELECTION = "candidate_selection"
    EXTRACTION_PLANNING = "extraction_planning"
    SOURCE_EXTRACTION = "source_extraction"
    CONTRACT_GENERATION = "contract_generation"
    COMPATIBILITY_ADAPTATION = "compatibility_adaptation"
    DEPENDENCY_RESOLUTION = "dependency_resolution"
    MODULE_INTEGRATION = "module_integration"
    UNIT_VALIDATION = "unit_validation"
    INTEGRATION_VALIDATION = "integration_validation"
    SECURITY_VALIDATION = "security_validation"
    END_TO_END_VALIDATION = "end_to_end_validation"
    PRODUCT_VERIFICATION = "product_verification"
    CODEBASE_CLEANUP = "codebase_cleanup"
    ARTIFACT_PACKAGING = "artifact_packaging"


STAGE_ORDER: list[BuildStage] = [
    BuildStage.BLUEPRINT_VALIDATION,
    BuildStage.CANDIDATE_DISCOVERY,
    BuildStage.REPOSITORY_ACQUISITION,
    BuildStage.REPOSITORY_ANALYSIS,
    BuildStage.CANDIDATE_SELECTION,
    BuildStage.EXTRACTION_PLANNING,
    BuildStage.SOURCE_EXTRACTION,
    BuildStage.CONTRACT_GENERATION,
    BuildStage.COMPATIBILITY_ADAPTATION,
    BuildStage.DEPENDENCY_RESOLUTION,
    BuildStage.MODULE_INTEGRATION,
    BuildStage.UNIT_VALIDATION,
    BuildStage.INTEGRATION_VALIDATION,
    BuildStage.SECURITY_VALIDATION,
    BuildStage.END_TO_END_VALIDATION,
    BuildStage.PRODUCT_VERIFICATION,
    BuildStage.CODEBASE_CLEANUP,
    BuildStage.ARTIFACT_PACKAGING,
]

BUILD_PIPELINE_VERSION = "2.1"


class ApprovedStage(StrEnum):
    """Human approval gates from docs 15.1."""

    BLUEPRINT = "blueprint"
    BLUEPRINT_CHANGE = "blueprint_change"
    REPLACE_IMPLEMENTATION = "replace_implementation"
    LICENSE_EXCEPTION = "license_exception"
    SECURITY_EXCEPTION = "security_exception"
    NEW_PAID_SERVICE = "new_paid_service"
    NEW_RUNTIME = "new_runtime"
    DESTRUCTIVE_OPERATION = "destructive_operation"
    PRODUCTION_DEPLOYMENT = "production_deployment"


class ApprovalStatus(StrEnum):
    PENDING = "pending"
    GRANTED = "granted"
    REJECTED = "rejected"


class AgentType(StrEnum):
    """Consolidated agent roles plus legacy task labels (ADR 0008)."""

    ORCHESTRATOR = "orchestrator"
    PLANNER = "planner"
    RESEARCHER = "researcher"
    INTEGRATOR = "integrator"
    REVIEWER = "reviewer"
    # Legacy labels remain readable so historical agent_tasks rows stay valid.
    PLANNING = "planning"
    DISCOVERY = "discovery"
    ANALYSIS = "analysis"
    SELECTION = "selection"
    EXTRACTION = "extraction"
    INTEGRATION = "integration"
    TESTING = "testing"
    REVIEW = "review"


class TaskStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class CandidateDecision(StrEnum):
    SHORTLISTED = "shortlisted"
    SELECTED = "selected"
    REJECTED = "rejected"
    NEEDS_REVIEW = "needs_review"


class IntegrationStatus(StrEnum):
    PENDING = "pending"
    EXTRACTED = "extracted"
    INTEGRATED = "integrated"
    FAILED = "failed"
    DEFERRED = "deferred"
