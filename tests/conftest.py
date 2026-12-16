"""Test setup.

Database tests run against a separate `<db>_test` database so they never touch the demo
data. It is created, migrated and seeded once per test session. When Postgres is not
running, the database tests are skipped and the unit tests still run.
"""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from core.config import Settings

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
DATA_TABLES = (
    "audit_log, decisions, agent_runs, cases, transactions, sub_accounts, accounts, "
    "messages, conversations"
)


def _use_test_database() -> str:
    settings = Settings()
    app_url = make_url(settings.database_url)
    test_db = f"{app_url.database}_test"
    agent_url = make_url(settings.agent_database_url).set(database=test_db)
    os.environ["DATABASE_URL"] = app_url.set(database=test_db).render_as_string(hide_password=False)
    os.environ["AGENT_DATABASE_URL"] = agent_url.render_as_string(hide_password=False)
    os.environ["ANTHROPIC_API_KEY"] = ""
    return test_db


def _prepare_database(test_db: str) -> bool:
    from alembic import command
    from alembic.config import Config

    admin_url = make_url(os.environ["DATABASE_URL"]).set(database="postgres")
    try:
        admin = create_engine(admin_url, isolation_level="AUTOCOMMIT")
        with admin.connect() as conn:
            exists = conn.scalar(
                text("SELECT 1 FROM pg_database WHERE datname = :d"), {"d": test_db}
            )
            if not exists:
                conn.execute(text(f'CREATE DATABASE "{test_db}"'))
        admin.dispose()
    except Exception:
        return False

    command.upgrade(Config(str(BACKEND_DIR / "alembic.ini")), "head")
    reseed()
    return True


def reseed() -> None:
    """Put the test database back to the freshly seeded demo data."""
    from sqlalchemy.orm import Session

    from db.seed import seed_members, seed_policies
    from db.session import get_engine

    with Session(get_engine()) as session, session.begin():
        session.execute(text(f"TRUNCATE {DATA_TABLES} RESTART IDENTITY CASCADE"))
        seed_policies(session)
        seed_members(session)


def pytest_configure(config: pytest.Config) -> None:
    test_db = _use_test_database()
    os.environ["TEST_DATABASE_READY"] = "1" if _prepare_database(test_db) else "0"


@pytest.fixture
def fresh_data() -> Iterator[None]:
    """For tests that decide cases or post refunds: start and end on clean demo data."""
    reseed()
    yield
    reseed()
