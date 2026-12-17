"""Daily spending cap for the language model, for a public demo."""

from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from core.config import get_settings
from db.models import AgentRun
from db.session import get_engine

BUDGET_REACHED = "Today's budget for the AI assistant is used up, so only the account checks ran."


def spent_today() -> Decimal:
    start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    with Session(get_engine()) as session:
        total = session.scalar(
            select(func.coalesce(func.sum(AgentRun.cost_usd), 0)).where(
                AgentRun.created_at >= start
            )
        )
    return Decimal(total or 0)


def budget_reached() -> bool:
    limit = get_settings().llm_daily_budget_usd
    return limit is not None and spent_today() >= limit
