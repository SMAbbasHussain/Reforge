"""Initial schema for every Reforge domain entity.

Revision ID: 0001_initial
Revises:
Create Date: 2026-01-01

The revision is metadata driven so the same migration produces JSONB and
Postgres-specific indexes in production and stays portable for SQLite test
databases. Postgres-only objects (pgvector column, GIN full-text index) are
created inside savepoints so a missing extension cannot abort the migration.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op
from reforge_api.domain.models import Base
from sqlalchemy.engine import Connection

revision: str = "0001_initial"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _try(connection: Connection, sql: str) -> bool:
    try:
        with connection.begin_nested():
            connection.exec_driver_sql(sql)
        return True
    except Exception:
        return False


def upgrade() -> None:
    connection = op.get_bind()
    Base.metadata.create_all(bind=connection)

    if connection.dialect.name != "postgresql":
        return

    _try(connection, "CREATE EXTENSION IF NOT EXISTS vector")
    _try(
        connection,
        "CREATE INDEX IF NOT EXISTS ix_document_chunks_fts "
        "ON document_chunks USING GIN (to_tsvector('english', search_text))",
    )
    if _try(connection, "ALTER TABLE document_chunks ADD COLUMN IF NOT EXISTS embedding_vec vector(1536)"):
        _try(
            connection,
            "CREATE INDEX IF NOT EXISTS ix_document_chunks_embedding "
            "ON document_chunks USING ivfflat (embedding_vec vector_cosine_ops) WITH (lists = 100)",
        )
    _try(
        connection,
        "CREATE INDEX IF NOT EXISTS ix_repositories_name ON repositories (name)",
    )


def downgrade() -> None:
    connection = op.get_bind()
    Base.metadata.drop_all(bind=connection)
