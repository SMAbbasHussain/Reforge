"""Isolated execution infrastructure (docs 9.2, 16.2, 19.4)."""

from reforge_api.execution.git_ops import (
    checkpoint,
    clone_repository,
    init_repository,
    resolve_commit,
    rollback,
    working_tree_digest,
)
from reforge_api.execution.sandbox import (
    DockerSandbox,
    FakeSandbox,
    SandboxManager,
    SandboxResult,
    get_sandbox,
    reset_sandbox,
)
from reforge_api.execution.workspaces import (
    create_workspace,
    resolve_workspace,
    workspace_checkpoint,
    workspace_rollback,
)

__all__ = [
    "DockerSandbox",
    "FakeSandbox",
    "SandboxManager",
    "SandboxResult",
    "checkpoint",
    "clone_repository",
    "create_workspace",
    "get_sandbox",
    "init_repository",
    "reset_sandbox",
    "resolve_commit",
    "resolve_workspace",
    "rollback",
    "workspace_checkpoint",
    "workspace_rollback",
    "working_tree_digest",
]
