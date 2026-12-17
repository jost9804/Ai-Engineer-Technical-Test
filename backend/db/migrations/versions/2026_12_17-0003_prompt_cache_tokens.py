"""prompt cache tokens on agent steps

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-17 10:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("agent_runs", sa.Column("cache_read_tokens", sa.Integer(), nullable=True))
    op.add_column("agent_runs", sa.Column("cache_write_tokens", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("agent_runs", "cache_write_tokens")
    op.drop_column("agent_runs", "cache_read_tokens")
