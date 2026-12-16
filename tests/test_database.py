"""Integration tests for the schema, the seed data and the agent's read-only user.

They run against the test database prepared in conftest.py and are skipped when
Postgres is not running.
"""

import os
from collections.abc import Iterator
from decimal import Decimal

import pytest
from sqlalchemy import Engine, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from db.models import Account, Case, Conversation, Policy, SubAccount, Transaction
from db.session import get_agent_engine, get_engine

pytestmark = pytest.mark.skipif(
    os.environ.get("TEST_DATABASE_READY") != "1", reason="Postgres is not running"
)


@pytest.fixture
def session() -> Iterator[Session]:
    with Session(get_engine()) as s:
        if not s.scalar(select(Conversation.id).limit(1)):
            pytest.skip("Seed data not loaded")
        yield s


@pytest.fixture
def agent_engine() -> Engine:
    return get_agent_engine()


def _checking_transactions(session: Session, member_id: str) -> list[Transaction]:
    return list(
        session.scalars(
            select(Transaction)
            .join(SubAccount, SubAccount.id == Transaction.sub_account_id)
            .join(Account, Account.id == SubAccount.account_id)
            .where(Account.member_id == member_id, SubAccount.type == "CHECKING")
            .order_by(Transaction.posting_ref)
        )
    )


def test_every_ledger_is_consistent(session: Session) -> None:
    for sub in session.scalars(select(SubAccount)):
        txs = list(
            session.scalars(
                select(Transaction)
                .where(Transaction.sub_account_id == sub.id)
                .order_by(Transaction.posting_ref)
            )
        )
        if not txs:
            continue
        for previous, current in zip(txs, txs[1:], strict=False):
            assert current.balance_after == previous.balance_after + current.amount
        assert sub.balance == txs[-1].balance_after


def test_posting_ref_starts_with_the_posting_date(session: Session) -> None:
    for tx in session.scalars(select(Transaction)):
        assert tx.posting_ref.startswith(tx.date.strftime("%Y%m%d"))


def test_spec_scenario_posts_bill_before_paycheck(session: Session) -> None:
    txs = _checking_transactions(session, "10001")
    fee_day = max(t.date for t in txs)
    last_three = [t for t in txs if t.date == fee_day]

    assert [t.posting_ref[-4:] for t in last_three] == ["0001", "0002", "0003"]
    assert [t.amount for t in last_three] == [
        Decimal("-60.00"),
        Decimal("-35.00"),
        Decimal("1400.00"),
    ]
    assert [t.balance_after for t in last_three] == [
        Decimal("-40.00"),
        Decimal("-75.00"),
        Decimal("1325.00"),
    ]


def test_every_open_conversation_has_a_case(session: Session) -> None:
    open_conversations = set(
        session.scalars(select(Conversation.id).where(Conversation.status != "closed"))
    )
    cased = set(session.scalars(select(Case.conversation_id)))

    assert open_conversations == cased
    assert len(cased) == 10


def test_policies_are_searchable(session: Session) -> None:
    query = text("SELECT slug FROM policies WHERE tsv @@ plainto_tsquery('english', :q)")
    slugs = set(session.scalars(query, {"q": "refund limit 12 months"}))

    assert "refund-limit" in slugs
    assert session.query(Policy).count() == 6


def test_agent_user_can_read_customer_data(agent_engine: Engine) -> None:
    with agent_engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM transactions")).scalar_one() > 0


def test_agent_user_cannot_write(agent_engine: Engine) -> None:
    with agent_engine.connect() as conn, pytest.raises(DBAPIError):
        conn.execute(
            text(
                "INSERT INTO transactions "
                "(sub_account_id, date, description, amount, balance_after, posting_ref) "
                "VALUES (1, current_date, 'x', 500, 500, '20990101-0001')"
            )
        )


def test_agent_user_cannot_read_decisions(agent_engine: Engine) -> None:
    with agent_engine.connect() as conn, pytest.raises(DBAPIError):
        conn.execute(text("SELECT * FROM decisions"))
