"""Domain errors translated into the API error envelope."""

from __future__ import annotations

from typing import Any


class ReforgeError(Exception):
    status_code = 400
    code = "reforge_error"

    def __init__(
        self,
        message: str,
        *,
        details: dict[str, Any] | None = None,
        status_code: int | None = None,
        code: str | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}
        if status_code is not None:
            self.status_code = status_code
        if code is not None:
            self.code = code


class Unauthorized(ReforgeError):
    status_code = 401
    code = "unauthorized"


class NotFound(ReforgeError):
    status_code = 404
    code = "not_found"


class Forbidden(ReforgeError):
    status_code = 403
    code = "forbidden"


class Conflict(ReforgeError):
    status_code = 409
    code = "conflict"


class ValidationFailed(ReforgeError):
    status_code = 422
    code = "validation_failed"


class ApprovalRequired(ReforgeError):
    status_code = 409
    code = "approval_required"


class PlanningModeViolation(ReforgeError):
    status_code = 409
    code = "planning_mode_violation"


class BudgetExceeded(ReforgeError):
    status_code = 429
    code = "budget_exceeded"


class SandboxUnavailable(ReforgeError):
    status_code = 503
    code = "sandbox_unavailable"


class ProviderError(ReforgeError):
    status_code = 502
    code = "provider_error"
