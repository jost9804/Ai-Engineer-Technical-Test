"""Posts a fee refund to the ledger. Only the API's decision flow calls this."""

from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from core.banking import REFUND_DESCRIPTION
from db.models import AuditLog, SubAccount, Transaction


def execute_refund(
    session: Session,
    *,
    case_id: int,
    sub_account_id: int,
    amount: Decimal,
    staff_id: str,
    today: date | None = None,
) -> Transaction:
    """Add a refund transaction inside the caller's database transaction.

    The sub-account row is locked, so two refunds can't read the same balance.
    """
    if amount <= 0:
        raise ValueError("A refund must be a positive amount.")
    today = today or date.today()

    sub_account = session.get_one(SubAccount, sub_account_id, with_for_update=True)
    last_ref = session.scalar(
        select(func.max(Transaction.posting_ref)).where(
            Transaction.sub_account_id == sub_account_id, Transaction.date == today
        )
    )
    sequence = int(last_ref[-4:]) + 1 if last_ref else 1

    sub_account.balance += amount
    sub_account.available += amount
    refund = Transaction(
        sub_account_id=sub_account_id,
        date=today,
        description=REFUND_DESCRIPTION,
        amount=amount,
        balance_after=sub_account.balance,
        posting_ref=f"{today:%Y%m%d}-{sequence:04d}",
    )
    session.add(refund)
    session.flush()
    session.add(
        AuditLog(
            actor=staff_id,
            action="refund.executed",
            case_id=case_id,
            details={
                "transaction_id": refund.id,
                "sub_account_id": sub_account_id,
                "amount": str(amount),
                "posting_ref": refund.posting_ref,
            },
        )
    )
    return refund
