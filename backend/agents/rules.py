"""Decision rules. Pure functions: no database, no LLM, fully unit tested.

Money decisions live here, in plain code, so they are predictable and cannot be talked
into anything by a customer message.
"""

from collections import defaultdict
from datetime import date
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel

from core.banking import is_overdraft_fee, mask_account, usd
from tools.schemas import Tx

ZERO = Decimal("0.00")


class Outcome(StrEnum):
    REFUND = "refund"
    NO_REFUND = "no_refund"
    ESCALATE = "escalate"
    ASK_CUSTOMER = "ask_customer"
    MANUAL_REVIEW = "manual_review"


class FeeDay(BaseModel):
    """Everything that happened on one account on the day one or more fees were charged."""

    date: date
    sub_account_id: int
    account_label: str
    fee_ids: list[int]
    total_fee: Decimal
    opening_balance: Decimal
    lowest_balance: Decimal
    lowest_balance_if_deposits_first: Decimal
    caused_by_posting_order: bool
    explanation: str
    transactions: list[Tx]


class Check(BaseModel):
    label: str
    passed: bool
    detail: str


class PolicySettings(BaseModel):
    staff_refund_limit: Decimal = Decimal("50.00")
    max_refunds_per_year: int = 2


class Recommendation(BaseModel):
    outcome: Outcome
    amount: Decimal | None = None
    reason: str
    policy_slug: str | None = None
    checks: list[Check] = []


def find_fee_days(transactions: list[Tx]) -> list[FeeDay]:
    """Group transactions by account and day, and analyze every day that has a fee."""
    days: dict[tuple[int, date], list[Tx]] = defaultdict(list)
    for tx in transactions:
        days[(tx.sub_account_id, tx.date)].append(tx)

    fee_days = [
        analyze_fee_day(txs)
        for txs in days.values()
        if any(is_overdraft_fee(t.description, t.amount) for t in txs)
    ]
    return sorted(fee_days, key=lambda d: d.date)


def analyze_fee_day(day_txs: list[Tx]) -> FeeDay:
    """Would the account have stayed above zero if that day's deposits had posted first?"""
    txs = sorted(day_txs, key=lambda t: t.posting_ref)
    fees = [t for t in txs if is_overdraft_fee(t.description, t.amount)]
    others = [t for t in txs if t not in fees]
    deposits = [t for t in others if t.amount > 0]
    payments = [t for t in others if t.amount < 0]

    opening = txs[0].balance_after - txs[0].amount
    lowest = min([opening, *(t.balance_after for t in txs)])

    # Replay the day in the most favorable order, without the fees.
    balance = opening + sum((t.amount for t in deposits), ZERO)
    lowest_if_deposits_first = min(opening, balance)
    for t in payments:
        balance += t.amount
        lowest_if_deposits_first = min(lowest_if_deposits_first, balance)

    caused = lowest < 0 and lowest_if_deposits_first >= 0
    total_fee = -sum((f.amount for f in fees), ZERO)

    return FeeDay(
        date=txs[0].date,
        sub_account_id=txs[0].sub_account_id,
        account_label=f"{txs[0].sub_account_name} {mask_account(txs[0].account_number)}",
        fee_ids=[f.id for f in fees],
        total_fee=total_fee,
        opening_balance=opening,
        lowest_balance=lowest,
        lowest_balance_if_deposits_first=lowest_if_deposits_first,
        caused_by_posting_order=caused,
        explanation=_explain(caused, payments, deposits, lowest_if_deposits_first),
        transactions=txs,
    )


def _explain(caused: bool, payments: list[Tx], deposits: list[Tx], lowest_if_first: Decimal) -> str:
    paid = usd(-sum((p.amount for p in payments), ZERO))
    if caused:
        received = usd(sum((d.amount for d in deposits), ZERO))
        return (
            f"A {paid} payment posted before a {received} deposit from the same day. "
            "If the deposit had posted first, the balance would have stayed above $0."
        )
    if not deposits:
        return f"No money came in that day, so the {paid} payment took the balance below $0."
    return (
        "Even counting that day's deposits first, the balance would have dropped to "
        f"{usd(lowest_if_first)}."
    )


def select_fee_day(fee_days: list[FeeDay], mentioned_date: date | None) -> FeeDay | None:
    """The fee the member is asking about, or None when we can't tell."""
    if mentioned_date is not None:
        matches = [d for d in fee_days if d.date == mentioned_date]
        return matches[0] if len(matches) == 1 else None
    return fee_days[0] if len(fee_days) == 1 else None


def decide(
    fee_day: FeeDay,
    refunds_last_12_months: int,
    in_good_standing: bool,
    policy: PolicySettings,
) -> Recommendation:
    within_limit = fee_day.total_fee <= policy.staff_refund_limit
    under_yearly_limit = refunds_last_12_months < policy.max_refunds_per_year

    checks = [
        Check(
            label="Fee caused by posting order",
            passed=fee_day.caused_by_posting_order,
            detail=fee_day.explanation,
        ),
        Check(
            label="Refunds in the last 12 months",
            passed=under_yearly_limit,
            detail=f"{refunds_last_12_months} of {policy.max_refunds_per_year} used",
        ),
        Check(
            label="Member in good standing",
            passed=in_good_standing,
            detail="No recent late fees on loans"
            if in_good_standing
            else "A loan had a late fee in the last 90 days",
        ),
        Check(
            label="Within your approval limit",
            passed=within_limit,
            detail=f"{usd(fee_day.total_fee)} of your {usd(policy.staff_refund_limit)} limit",
        ),
    ]

    def result(
        outcome: Outcome, reason: str, slug: str, amount: Decimal | None = None
    ) -> Recommendation:
        return Recommendation(
            outcome=outcome, amount=amount, reason=reason, policy_slug=slug, checks=checks
        )

    if not fee_day.caused_by_posting_order:
        return result(
            Outcome.NO_REFUND,
            f"Don't refund. The fee was correct: {fee_day.explanation}",
            "fee-refund-eligibility",
        )
    if not under_yearly_limit:
        return result(
            Outcome.NO_REFUND,
            f"Don't refund. The member already received {refunds_last_12_months} fee refunds "
            "in the last 12 months, the most the policy allows.",
            "refund-limit",
        )
    if not in_good_standing:
        return result(
            Outcome.NO_REFUND,
            "Don't refund. A loan had a late fee in the last 90 days, so the member isn't "
            "in good standing.",
            "good-standing",
        )
    if not within_limit:
        return result(
            Outcome.ESCALATE,
            f"Refund {usd(fee_day.total_fee)}, but it's above your "
            f"{usd(policy.staff_refund_limit)} limit, so a supervisor needs to approve it.",
            "staff-authority",
            fee_day.total_fee,
        )
    return result(
        Outcome.REFUND,
        f"Refund {usd(fee_day.total_fee)}. {fee_day.explanation}",
        "fee-refund-eligibility",
        fee_day.total_fee,
    )
