"""Integration tests for the agent's read-only tools, using the seeded test database."""

import os
from datetime import date, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from agents.rules import find_fee_days
from db.models import Conversation
from db.session import get_engine
from tools.evidence import (
    get_conversation,
    get_member_accounts,
    get_recent_transactions,
    get_refund_history,
    is_in_good_standing,
)
from tools.policies import get_policy, quote_rule, search_policies

pytestmark = pytest.mark.skipif(
    os.environ.get("TEST_DATABASE_READY") != "1", reason="Postgres is not running"
)

FEE_DAY = date.today() - timedelta(days=2)


def open_conversation_id(member_id: str) -> int:
    with Session(get_engine()) as s:
        return s.scalars(
            select(Conversation.id).where(
                Conversation.member_id == member_id, Conversation.status != "closed"
            )
        ).one()


def test_conversation_marks_member_and_staff_messages() -> None:
    conv = get_conversation(open_conversation_id("10010"))

    assert conv is not None
    assert conv.member_id == "10010"
    assert [m.from_member for m in conv.messages] == [True, False, True]
    assert len(conv.member_messages) == 2


def test_missing_conversation_returns_none() -> None:
    assert get_conversation(9999) is None


def test_member_accounts_include_every_account() -> None:
    accounts = get_member_accounts("10010")

    assert {a.type for a in accounts} == {"SAVINGS", "CHECKING"}
    assert accounts[0].is_primary


def test_recent_transactions_find_the_spec_fee() -> None:
    days = find_fee_days(get_recent_transactions("10001"))

    assert len(days) == 1
    assert days[0].date == FEE_DAY
    assert days[0].caused_by_posting_order


def test_fee_on_a_second_account_is_found() -> None:
    days = find_fee_days(get_recent_transactions("10010"))

    assert len(days) == 1
    assert days[0].caused_by_posting_order


def test_refund_history_counts_last_12_months() -> None:
    assert len(get_refund_history("10002")) == 2
    assert get_refund_history("10001") == []


def test_good_standing_depends_on_recent_loan_late_fees() -> None:
    assert is_in_good_standing("10001")
    assert not is_in_good_standing("10009")


def test_policy_quote_is_the_exact_rule() -> None:
    policy = get_policy("refund-limit")

    assert policy is not None
    assert quote_rule(policy).startswith("A member can receive at most 2 Courtesy Pay fee refunds")


def test_policy_search_ranks_the_relevant_policy_first() -> None:
    results = search_policies("supervisor approval above staff limit")

    assert results[0].slug == "staff-authority"
