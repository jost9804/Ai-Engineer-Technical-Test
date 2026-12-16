"""Small helpers about how the core banking ledger describes things."""

from decimal import Decimal

FEE_DESCRIPTION = "COURTESY PAY FEE"
REFUND_DESCRIPTION = "COURTESY PAY FEE REFUND"
LATE_FEE_MARKER = "LATE FEE"


def is_overdraft_fee(description: str, amount: Decimal) -> bool:
    text = description.upper()
    return (
        amount < 0
        and ("COURTESY PAY FEE" in text or "OVERDRAFT FEE" in text)
        and "REFUND" not in text
    )


def is_fee_refund(description: str, amount: Decimal) -> bool:
    return amount > 0 and "FEE REFUND" in description.upper()


def mask_account(account_number: str) -> str:
    return f"••{account_number[-4:]}"


def usd(amount: Decimal) -> str:
    sign = "-" if amount < 0 else ""
    return f"{sign}${abs(amount):,.2f}"
