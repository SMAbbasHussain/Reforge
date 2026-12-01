"""Persisted per-module reuse surface and integration contract.

Revision ID: 0005_module_integration_contract
Revises: 0004_byok_and_surfaces
Create Date: 2026-12-01

Reuse evaluation now upgrades a blueprint module to its reuse-optimal
composition strategy and records the integration contract (dependency spec,
HTTP base URL/auth env vars, service descriptor or source attribution) on the
blueprint version the user approves. Build orchestration consumes that
persisted contract instead of re-deciding it after approval.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005_module_integration_contract"
down_revision: str | None = "0004_byok_and_surfaces"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _columns(table: str) -> set[str]:
    inspector = sa.inspect(op.get_bind())
    return {column["name"] for column in inspector.get_columns(table)}


def upgrade() -> None:
    if "integration" not in _columns("modules"):
        op.add_column(
            "modules",
            sa.Column(
                "integration",
                sa.JSON(),
                nullable=False,
                server_default=sa.text("'{}'"),
            ),
        )


def downgrade() -> None:
    if "integration" in _columns("modules"):
        op.drop_column("modules", "integration")
