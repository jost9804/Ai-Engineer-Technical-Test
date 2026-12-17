"""What the assistant has cost so far, for the footer of the review screen."""

from decimal import Decimal

from pydantic import BaseModel
from sqlalchemy import distinct, func, select
from sqlalchemy.orm import Session

from db.models import AgentRun
from db.session import get_engine


class Stats(BaseModel):
    analyses: int
    total_cost_usd: Decimal
    average_cost_usd: Decimal
    cache_read_tokens: int


def get_stats() -> Stats:
    with Session(get_engine()) as session:
        analyses, total, cached = session.execute(
            select(
                func.count(distinct(AgentRun.run_id)),
                func.coalesce(func.sum(AgentRun.cost_usd), 0),
                func.coalesce(func.sum(AgentRun.cache_read_tokens), 0),
            )
        ).one()
    total = Decimal(total)
    average = (total / analyses).quantize(Decimal("0.000001")) if analyses else Decimal("0")
    return Stats(
        analyses=analyses,
        total_cost_usd=total,
        average_cost_usd=average,
        cache_read_tokens=int(cached),
    )
