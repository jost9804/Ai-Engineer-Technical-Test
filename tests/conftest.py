"""Test setup.

Database tests run against a separate `<db>_test` database so they never touch the demo
data. It is created, migrated and seeded once per test session. When Postgres is not
running, the database tests are skipped and the unit tests still run. The language model
is never called: the API key is cleared for the whole test session.
"""

import os
from collections.abc import Iterator

import pytest

from db.admin import prepare_database, reset_demo_data, use_database_copy


def pytest_configure(config: pytest.Config) -> None:
    os.environ["ANTHROPIC_API_KEY"] = ""
    name = use_database_copy("test")
    os.environ["TEST_DATABASE_READY"] = "1" if prepare_database(name) else "0"


@pytest.fixture
def fresh_data() -> Iterator[None]:
    """For tests that decide cases or post refunds: start and end on clean demo data."""
    reset_demo_data()
    yield
    reset_demo_data()
