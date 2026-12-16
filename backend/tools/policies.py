"""Policy lookup. Short documents, so Postgres full-text search is enough."""

from sqlalchemy import Engine, select, text

from db.models import Policy
from db.session import get_agent_engine
from tools.schemas import PolicyDoc


def get_policy(slug: str, engine: Engine | None = None) -> PolicyDoc | None:
    with (engine or get_agent_engine()).connect() as conn:
        row = conn.execute(
            select(Policy.slug, Policy.title, Policy.body).where(Policy.slug == slug)
        ).one_or_none()
    return PolicyDoc.model_validate(row._mapping) if row else None


def search_policies(query: str, limit: int = 3, engine: Engine | None = None) -> list[PolicyDoc]:
    """Policies matching any word of the query, most relevant first."""
    sql = text(
        """
        SELECT slug, title, body
        FROM policies,
             to_tsquery('english', replace(plainto_tsquery('english', :q)::text, '&', '|')) AS q
        WHERE tsv @@ q
        ORDER BY ts_rank(tsv, q) DESC
        LIMIT :limit
        """
    )
    with (engine or get_agent_engine()).connect() as conn:
        rows = conn.execute(sql, {"q": query, "limit": limit}).all()
    return [PolicyDoc.model_validate(r._mapping) for r in rows]


def quote_rule(policy: PolicyDoc) -> str:
    """The first paragraph of a policy: the rule itself, word for word."""
    return policy.body.split("\n\n", 1)[0].strip()
