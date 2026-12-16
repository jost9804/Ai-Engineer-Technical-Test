"""read-only database role for the agent

The agent only reads customer data and policies. It connects as `agent_ro`, which can
SELECT from those tables and nothing else, so it cannot write refunds, decisions or
case data even if it misbehaves.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-16 17:30:00.000000

"""

import re
from collections.abc import Sequence

from alembic import op

from core.config import get_settings

revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ROLE = "agent_ro"
READABLE_TABLES = (
    "conversations",
    "messages",
    "accounts",
    "sub_accounts",
    "transactions",
    "policies",
)


def _password() -> str:
    password = get_settings().agent_db_password
    if not re.fullmatch(r"[A-Za-z0-9_\-]{6,64}", password):
        raise ValueError("AGENT_DB_PASSWORD must be 6-64 letters, digits, '_' or '-'")
    return password


def upgrade() -> None:
    password = _password()
    op.execute(
        f"""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '{ROLE}') THEN
                CREATE ROLE {ROLE} LOGIN PASSWORD '{password}';
            ELSE
                ALTER ROLE {ROLE} LOGIN PASSWORD '{password}';
            END IF;
            EXECUTE format('GRANT CONNECT ON DATABASE %I TO {ROLE}', current_database());
        END
        $$;
        """
    )
    op.execute(f"REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {ROLE}")
    op.execute(f"GRANT USAGE ON SCHEMA public TO {ROLE}")
    op.execute(f"GRANT SELECT ON {', '.join(READABLE_TABLES)} TO {ROLE}")
    op.execute(f"ALTER ROLE {ROLE} SET default_transaction_read_only = on")


def downgrade() -> None:
    op.execute(f"REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {ROLE}")
    op.execute(f"REVOKE USAGE ON SCHEMA public FROM {ROLE}")
    op.execute(
        f"""
        DO $$
        BEGIN
            EXECUTE format('REVOKE CONNECT ON DATABASE %I FROM {ROLE}', current_database());
        END
        $$;
        """
    )
    op.execute(f"DROP ROLE IF EXISTS {ROLE}")
