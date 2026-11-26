"""Composition policy columns: target license/chassis/schema and build metrics.

Revision ID: 0002_composition_policy
Revises: 0001_initial
Create Date: 2026-11-26

The initial migration is metadata driven, so fresh databases already contain
these columns. This revision adds them to databases created before schema 1.1
and is safe to run either way.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_composition_policy"
down_revision: str | None = "0001_initial"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _columns(table: str) -> set[str]:
    inspector = sa.inspect(op.get_bind())
    return {column["name"] for column in inspector.get_columns(table)}


def upgrade() -> None:
    project_columns = _columns("projects")
    if "target_license" not in project_columns:
        op.add_column(
            "projects",
            sa.Column("target_license", sa.String(64), nullable=False, server_default="PROPRIETARY"),
        )
    if "target_chassis" not in project_columns:
        op.add_column("projects", sa.Column("target_chassis", sa.JSON(), nullable=True))
    if "canonical_schema" not in project_columns:
        op.add_column("projects", sa.Column("canonical_schema", sa.JSON(), nullable=True))

    module_columns = _columns("modules")
    if "composition_strategy" not in module_columns:
        op.add_column(
            "modules",
            sa.Column("composition_strategy", sa.String(32), nullable=False, server_default="extract"),
        )
    if "package_dependencies" not in module_columns:
        op.add_column("modules", sa.Column("package_dependencies", sa.JSON(), nullable=True))

    build_columns = _columns("builds")
    if "metrics" not in build_columns:
        op.add_column("builds", sa.Column("metrics", sa.JSON(), nullable=True))


def downgrade() -> None:
    build_columns = _columns("builds")
    if "metrics" in build_columns:
        op.drop_column("builds", "metrics")

    module_columns = _columns("modules")
    if "package_dependencies" in module_columns:
        op.drop_column("modules", "package_dependencies")
    if "composition_strategy" in module_columns:
        op.drop_column("modules", "composition_strategy")

    project_columns = _columns("projects")
    if "canonical_schema" in project_columns:
        op.drop_column("projects", "canonical_schema")
    if "target_chassis" in project_columns:
        op.drop_column("projects", "target_chassis")
    if "target_license" in project_columns:
        op.drop_column("projects", "target_license")
