"""Separate copies of the database for tests and evals, so they never touch the demo data."""

import os
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from core.config import Settings, get_settings
from db.session import get_agent_engine, get_engine

BACKEND_DIR = Path(__file__).resolve().parents[1]
DATA_TABLES = (
    "audit_log, decisions, agent_runs, cases, transactions, sub_accounts, accounts, "
    "messages, conversations"
)


def use_database_copy(suffix: str) -> str:
    """Point both database users at `<db>_<suffix>` for the rest of this process."""
    settings = Settings()
    app_url = make_url(settings.database_url)
    name = f"{app_url.database}_{suffix}"
    agent_url = make_url(settings.agent_database_url).set(database=name)
    os.environ["DATABASE_URL"] = app_url.set(database=name).render_as_string(hide_password=False)
    os.environ["AGENT_DATABASE_URL"] = agent_url.render_as_string(hide_password=False)
    get_settings.cache_clear()
    get_engine.cache_clear()
    get_agent_engine.cache_clear()
    return name


def prepare_database(name: str) -> bool:
    """Create the database if needed, migrate it and load the demo data.

    Returns False when Postgres is not reachable.
    """
    from alembic import command
    from alembic.config import Config

    admin_url = make_url(get_settings().database_url).set(database="postgres")
    admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as conn:
            exists = conn.scalar(text("SELECT 1 FROM pg_database WHERE datname = :d"), {"d": name})
            if not exists:
                conn.execute(text(f'CREATE DATABASE "{name}"'))
    except OperationalError:
        return False
    finally:
        admin.dispose()

    command.upgrade(Config(str(BACKEND_DIR / "alembic.ini")), "head")
    reset_demo_data()
    return True


def reset_demo_data() -> None:
    """Empty every data table and load the demo members and policies again."""
    from db.seed import seed_members, seed_policies

    with Session(get_engine()) as session, session.begin():
        session.execute(text(f"TRUNCATE {DATA_TABLES} RESTART IDENTITY CASCADE"))
        seed_policies(session)
        seed_members(session)
