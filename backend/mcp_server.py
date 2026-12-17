"""MCP server with the agent's read-only evidence tools.

Lets an MCP client (Claude Desktop, Claude Code, an IDE) look up the same evidence the agent
uses: accounts, transactions, refund history, good standing, the fee day analysis and the
policies. It connects as the read-only `agent_ro` database user, never returns full
account numbers, and has no tool that changes anything: refunds stay in the review screen.

    cd backend
    uv run python -m mcp_server        # stdio, for local MCP clients
"""

from typing import Annotated

from mcp.server import MCPServer
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field

from agents.rules import find_fee_days
from agents.schemas import FeeView
from core.banking import mask_account
from tools import evidence, policies
from tools.schemas import PolicyDoc, Tx

MemberId = Annotated[str, Field(pattern=r"^\d{5,10}$", description="Member number, e.g. 10001")]
READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, open_world_hint=False)

mcp = MCPServer(
    "fee-refund-evidence",
    instructions=(
        "Read-only lookups for credit union fee refund cases. Amounts are in USD. "
        "Account numbers are masked. These tools cannot refund or change anything."
    ),
)


class Account(BaseModel):
    account: str
    type: str
    is_primary: bool
    balance: str
    available: str


class Transaction(BaseModel):
    account: str
    date: str
    description: str
    amount: str
    balance_after: str
    posting_ref: str


class GoodStanding(BaseModel):
    in_good_standing: bool
    rule: str


def _transaction(tx: Tx) -> Transaction:
    return Transaction(
        account=f"{tx.sub_account_name} {mask_account(tx.account_number)}",
        date=tx.date.isoformat(),
        description=tx.description,
        amount=str(tx.amount),
        balance_after=str(tx.balance_after),
        posting_ref=tx.posting_ref,
    )


@mcp.tool(title="Member accounts", annotations=READ_ONLY)
def member_accounts(member_id: MemberId) -> list[Account]:
    """Every sub-account the member owns, with balances. Empty for an unknown member."""
    return [
        Account(
            account=f"{a.name} {mask_account(a.account_number)}",
            type=a.type,
            is_primary=a.is_primary,
            balance=str(a.balance),
            available=str(a.available),
        )
        for a in evidence.get_member_accounts(member_id)
    ]


@mcp.tool(title="Recent transactions", annotations=READ_ONLY)
def recent_transactions(
    member_id: MemberId, days: Annotated[int, Field(ge=1, le=90)] = 30
) -> list[Transaction]:
    """Transactions on all the member's accounts, in the order the bank posted them."""
    return [_transaction(t) for t in evidence.get_recent_transactions(member_id, days=days)]


@mcp.tool(title="Fee refund history", annotations=READ_ONLY)
def refund_history(
    member_id: MemberId, months: Annotated[int, Field(ge=1, le=24)] = 12
) -> list[Transaction]:
    """Courtesy Pay fee refunds the member already received."""
    return [_transaction(t) for t in evidence.get_refund_history(member_id, months=months)]


@mcp.tool(title="Good standing", annotations=READ_ONLY)
def good_standing(member_id: MemberId) -> GoodStanding:
    """Whether the member is in good standing (no loan late fee in the last 90 days)."""
    return GoodStanding(
        in_good_standing=evidence.is_in_good_standing(member_id),
        rule="No late fee on any loan in the last 90 days.",
    )


@mcp.tool(title="Overdraft fee days", annotations=READ_ONLY)
def fee_days(member_id: MemberId, days: Annotated[int, Field(ge=1, le=90)] = 30) -> list[FeeView]:
    """Each day with an overdraft fee, replayed with that day's deposits first.

    `caused_by_posting_order` is true when the balance would have stayed at or above $0 if
    the deposits had posted first. This is the same deterministic check the agent uses.
    """
    transactions = evidence.get_recent_transactions(member_id, days=days)
    return [FeeView.from_fee_day(day) for day in find_fee_days(transactions)]


@mcp.tool(title="Search policies", annotations=READ_ONLY)
def search_policies(query: Annotated[str, Field(min_length=2, max_length=200)]) -> list[PolicyDoc]:
    """Full-text search over the credit union's refund policies, best match first."""
    return policies.search_policies(query)


if __name__ == "__main__":
    mcp.run()
