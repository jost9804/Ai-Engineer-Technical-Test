from functools import lru_cache

from sqlalchemy import Engine, create_engine, text

from core.config import get_settings


@lru_cache
def get_engine() -> Engine:
    return create_engine(get_settings().database_url, pool_pre_ping=True)


def database_is_up() -> bool:
    try:
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


@lru_cache
def get_agent_engine() -> Engine:
    """Engine for the agent's tools. Connects as the read-only database user."""
    return create_engine(get_settings().agent_database_url, pool_pre_ping=True)
