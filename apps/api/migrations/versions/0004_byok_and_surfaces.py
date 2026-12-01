"""Bring-your-own-key credentials and reuse-surface analysis.

Revision ID: 0004_byok_and_surfaces
Revises: 0003_candidate_chassis_alignment
Create Date: 2026-12-01

Adds the encrypted provider credential store used by bring-your-own-key LLM
access, and the deterministic integration-surface inventory produced by
repository analysis.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_byok_and_surfaces"
down_revision: str | None = "0003_candidate_chassis_alignment"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _columns(table: str) -> set[str]:
    inspector = sa.inspect(op.get_bind())
    return {column["name"] for column in inspector.get_columns(table)}


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table("provider_credentials"):
        op.create_table(
            "provider_credentials",
            sa.Column("id", sa.String(length=64), primary_key=True),
            sa.Column(
                "user_id",
                sa.String(length=64),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("scope", sa.String(length=16), nullable=False, server_default="user"),
            sa.Column("scope_key", sa.String(length=80), nullable=False),
            sa.Column(
                "project_id",
                sa.String(length=64),
                sa.ForeignKey("projects.id", ondelete="CASCADE"),
                nullable=True,
            ),
            sa.Column("provider", sa.String(length=40), nullable=False),
            sa.Column("label", sa.String(length=120), nullable=False, server_default=""),
            sa.Column("encrypted_api_key", sa.Text(), nullable=False),
            sa.Column("key_hint", sa.String(length=16), nullable=False, server_default=""),
            sa.Column("base_url", sa.String(length=500), nullable=True),
            sa.Column("model_overrides", sa.JSON(), nullable=False),
            sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("last_tested_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("last_test_status", sa.String(length=32), nullable=True),
            sa.Column("last_test_error", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint(
                "user_id", "provider", "scope_key", name="uq_provider_credential_scope"
            ),
        )
        op.create_index(
            "ix_provider_credentials_user_id", "provider_credentials", ["user_id"]
        )
        op.create_index(
            "ix_provider_credentials_project_id", "provider_credentials", ["project_id"]
        )

    if "integration_surfaces" not in _columns("repository_analyses"):
        op.add_column(
            "repository_analyses",
            sa.Column(
                "integration_surfaces",
                sa.JSON(),
                nullable=False,
                server_default=sa.text("'[]'"),
            ),
        )


def downgrade() -> None:
    if "integration_surfaces" in _columns("repository_analyses"):
        op.drop_column("repository_analyses", "integration_surfaces")
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table("provider_credentials"):
        op.drop_table("provider_credentials")
