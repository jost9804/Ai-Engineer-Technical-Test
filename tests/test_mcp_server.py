"""The MCP server, called through an in-memory MCP client.

Each test opens its own client: the connection must be opened and closed in the same task.
"""

import os
from typing import Any

import pytest
from mcp import Client

from mcp_server import mcp

pytestmark = pytest.mark.skipif(
    os.environ.get("TEST_DATABASE_READY") != "1", reason="Postgres is not running"
)


async def call(tool: str, **arguments: Any) -> Any:
    async with Client(mcp, raise_exceptions=True) as client:
        result = await client.call_tool(tool, arguments)
    assert not result.is_error, result.content
    assert result.structured_content is not None
    content = result.structured_content
    return content["result"] if set(content) == {"result"} else content


async def test_every_tool_is_read_only() -> None:
    async with Client(mcp) as client:
        tools = (await client.list_tools()).tools

    assert {t.name for t in tools} == {
        "member_accounts",
        "recent_transactions",
        "refund_history",
        "good_standing",
        "fee_days",
        "search_policies",
    }
    assert all(t.annotations and t.annotations.read_only_hint for t in tools)


async def test_accounts_are_masked() -> None:
    accounts = await call("member_accounts", member_id="10001")
    transactions = await call("recent_transactions", member_id="10001")

    assert {a["account"] for a in accounts} == {"Share Savings ••0001", "Everyday Checking ••0001"}
    assert all("••" in t["account"] for t in transactions)
    assert "account_number" not in str(transactions)


async def test_fee_day_analysis_matches_the_agent() -> None:
    days = await call("fee_days", member_id="10001")
    real_overdraft = await call("fee_days", member_id="10003")

    assert [d["caused_by_posting_order"] for d in days] == [True]
    assert days[0]["total_fee"] == "35.00"
    assert [d["caused_by_posting_order"] for d in real_overdraft] == [False]


async def test_refund_history_and_good_standing() -> None:
    assert len(await call("refund_history", member_id="10002")) == 2
    assert (await call("good_standing", member_id="10009"))["in_good_standing"] is False


async def test_policy_search() -> None:
    found = await call("search_policies", query="refund limit per year")

    assert found[0]["slug"] == "refund-limit"


async def test_bad_member_id_is_rejected() -> None:
    async with Client(mcp) as client:
        response = await client.call_tool("member_accounts", {"member_id": "1; DROP TABLE"})

    assert response.is_error
