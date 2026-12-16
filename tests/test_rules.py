"""Unit tests for the decision rules. No database or LLM needed."""

from datetime import date
from decimal import Decimal

import pytest

from agents.rules import (
    Outcome,
    PolicySettings,
    analyze_fee_day,
    decide,
    find_fee_days,
    select_fee_day,
)
from tools.schemas import Tx

DAY = date(2026, 12, 14)
EARLIER = date(2026, 12, 5)
POLICY = PolicySettings(staff_refund_limit=Decimal("50.00"), max_refunds_per_year=2)

SPEC_DAY = [
    ("ACH DEBIT CITY POWER & LIGHT", "-60.00"),
    ("COURTESY PAY FEE", "-35.00"),
    ("PAYROLL DIRECT DEPOSIT", "1400.00"),
]
TWO_FEES_DAY = [
    ("ACH DEBIT RENT", "-60.00"),
    ("COURTESY PAY FEE", "-35.00"),
    ("ACH DEBIT PHONE", "-45.00"),
    ("COURTESY PAY FEE", "-35.00"),
    ("PAYROLL DIRECT DEPOSIT", "1600.00"),
]


def ledger(
    opening: str, entries: list[tuple[str, str]], day: date = DAY, start_id: int = 1
) -> list[Tx]:
    """Build one day of transactions in posting order."""
    balance = Decimal(opening)
    txs = []
    for i, (description, amount) in enumerate(entries, start=1):
        balance += Decimal(amount)
        txs.append(
            Tx(
                id=start_id + i,
                sub_account_id=1,
                account_number="7000100001",
                sub_account_name="Everyday Checking",
                sub_account_type="CHECKING",
                date=day,
                description=description,
                amount=Decimal(amount),
                balance_after=balance,
                posting_ref=f"{day:%Y%m%d}-{i:04d}",
            )
        )
    return txs


def test_spec_scenario_fee_was_caused_by_posting_order() -> None:
    day = analyze_fee_day(ledger("20.00", SPEC_DAY))

    assert day.caused_by_posting_order
    assert day.opening_balance == Decimal("20.00")
    assert day.lowest_balance == Decimal("-75.00")
    assert day.lowest_balance_if_deposits_first == Decimal("20.00")
    assert day.total_fee == Decimal("35.00")
    assert day.account_label == "Everyday Checking ••0001"
    assert "$60.00 payment posted before a $1,400.00 deposit" in day.explanation


def test_real_overdraft_is_not_caused_by_posting_order() -> None:
    day = analyze_fee_day(ledger("20.00", SPEC_DAY[:2]))

    assert not day.caused_by_posting_order
    assert "No money came in that day" in day.explanation


def test_deposit_too_small_to_cover_the_payment() -> None:
    entries = [
        ("ACH DEBIT RENT", "-500.00"),
        ("COURTESY PAY FEE", "-35.00"),
        ("MOBILE DEPOSIT", "100.00"),
    ]

    day = analyze_fee_day(ledger("20.00", entries))

    assert not day.caused_by_posting_order
    assert day.lowest_balance_if_deposits_first == Decimal("-380.00")


def test_two_fees_on_the_same_day_are_added_up() -> None:
    day = analyze_fee_day(ledger("10.00", TWO_FEES_DAY))

    assert day.caused_by_posting_order
    assert day.total_fee == Decimal("70.00")
    assert len(day.fee_ids) == 2


def test_fee_refunds_are_not_counted_as_fees() -> None:
    assert find_fee_days(ledger("20.00", [("COURTESY PAY FEE REFUND", "35.00")])) == []


def test_fee_days_are_grouped_by_day_and_sorted() -> None:
    later = ledger("20.00", SPEC_DAY, start_id=10)
    earlier = ledger("20.00", SPEC_DAY, day=EARLIER)

    days = find_fee_days(later + earlier)

    assert [d.date for d in days] == [EARLIER, DAY]


@pytest.mark.parametrize(
    ("mentioned", "expected"),
    [(None, None), (DAY, DAY), (EARLIER, EARLIER), (date(2026, 11, 1), None)],
    ids=["no-date", "latest", "earlier", "unknown-date"],
)
def test_select_fee_day_when_there_are_two_fees(
    mentioned: date | None, expected: date | None
) -> None:
    days = find_fee_days(
        ledger("20.00", SPEC_DAY, day=EARLIER) + ledger("20.00", SPEC_DAY, start_id=10)
    )

    selected = select_fee_day(days, mentioned)

    assert (selected.date if selected else None) == expected


def test_select_fee_day_with_a_single_fee_needs_no_date() -> None:
    days = find_fee_days(ledger("20.00", SPEC_DAY))

    assert select_fee_day(days, None) is days[0]


@pytest.mark.parametrize(
    ("opening", "entries", "refunds", "good_standing", "outcome", "policy_slug"),
    [
        ("20.00", SPEC_DAY, 0, True, Outcome.REFUND, "fee-refund-eligibility"),
        ("20.00", SPEC_DAY, 2, True, Outcome.NO_REFUND, "refund-limit"),
        ("20.00", SPEC_DAY, 0, False, Outcome.NO_REFUND, "good-standing"),
        ("20.00", SPEC_DAY[:2], 0, True, Outcome.NO_REFUND, "fee-refund-eligibility"),
        ("10.00", TWO_FEES_DAY, 0, True, Outcome.ESCALATE, "staff-authority"),
    ],
    ids=["refund", "yearly-limit", "not-in-good-standing", "fee-was-correct", "above-limit"],
)
def test_decide(
    opening: str,
    entries: list[tuple[str, str]],
    refunds: int,
    good_standing: bool,
    outcome: Outcome,
    policy_slug: str,
) -> None:
    rec = decide(analyze_fee_day(ledger(opening, entries)), refunds, good_standing, POLICY)

    assert rec.outcome == outcome
    assert rec.policy_slug == policy_slug
    assert len(rec.checks) == 4


def test_refund_amount_comes_from_the_ledger() -> None:
    rec = decide(analyze_fee_day(ledger("20.00", SPEC_DAY)), 0, True, POLICY)

    assert rec.amount == Decimal("35.00")
    assert rec.reason.startswith("Refund $35.00.")


def test_declined_refund_has_no_amount() -> None:
    rec = decide(analyze_fee_day(ledger("20.00", SPEC_DAY)), 2, True, POLICY)

    assert rec.amount is None
