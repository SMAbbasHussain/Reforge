"""Candidate evaluation chassis alignment.

Revision ID: 0003_candidate_chassis_alignment
Revises: 0002_composition_policy
Create Date: 2026-11-26

The initial metadata-driven migration creates this column on fresh databases.
This revision adds it to databases that predate ADR 0005/0009.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_candidate_chassis_alignment"
down_revision: str | None = "0002_composition_policy"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _columns(table: str) -> set[str]:
    inspector = sa.inspect(op.get_bind())
    return {column["name"] for column in inspector.get_columns(table)}


def upgrade() -> None:
    if "chassis_alignment" not in _columns("candidate_evaluations"):
        op.add_column(
            "candidate_evaluations",
            sa.Column("chassis_alignment", sa.Float(), nullable=False, server_default="0"),
        )


def downgrade() -> None:
    if "chassis_alignment" in _columns("candidate_evaluations"):
        op.drop_column("candidate_evaluations", "chassis_alignment")
