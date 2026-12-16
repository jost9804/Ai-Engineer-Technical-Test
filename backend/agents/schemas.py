"""What the agent stores in `cases.recommendation`, shaped for the staff screen."""

from datetime import date
from decimal import Decimal

from pydantic import BaseModel

from agents.classifier import Classification
from agents.rules import Check, FeeDay, Outcome
from core.banking import is_overdraft_fee


class TxView(BaseModel):
    date: date
    description: str
    amount: Decimal
    balance_after: Decimal
    posting_ref: str
    is_fee: bool


class FeeView(BaseModel):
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
    transactions: list[TxView]

    @classmethod
    def from_fee_day(cls, day: FeeDay) -> "FeeView":
        """Same analysis, without full account numbers."""
        return cls(
            **day.model_dump(exclude={"transactions"}),
            transactions=[
                TxView(
                    date=t.date,
                    description=t.description,
                    amount=t.amount,
                    balance_after=t.balance_after,
                    posting_ref=t.posting_ref,
                    is_fee=is_overdraft_fee(t.description, t.amount),
                )
                for t in day.transactions
            ],
        )


class PolicyQuote(BaseModel):
    slug: str
    title: str
    quote: str


class CaseRecommendation(BaseModel):
    run_id: str
    outcome: Outcome
    amount: Decimal | None
    reason: str
    policy: PolicyQuote | None
    checks: list[Check]
    fee: FeeView | None
    classification: Classification | None
    flags: list[str]
    review_reasons: list[str]
    draft: str | None
    draft_note: str | None
    cost_usd: Decimal
    latency_ms: int
