"""End-to-end runs of the agent graph over the seeded scenarios.

The database is real (the test database); the language model is replaced by fakes, so the
tests are fast, free and deterministic.
"""

import asyncio
import os
from datetime import date
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from agents import graph
from agents.classifier import Classification
from agents.drafter import ReplyBrief
from agents.llm import LLMUnavailable, Usage
from core.errors import Conflict, NotFound
from db.models import AgentRun, Case, Conversation
from db.session import get_engine
from tools.schemas import ConversationInfo

pytestmark = pytest.mark.skipif(
    os.environ.get("TEST_DATABASE_READY") != "1", reason="Postgres is not running"
)

USAGE = Usage(model="claude-haiku-5-5", input_tokens=800, output_tokens=120, latency_ms=5)


def classification(member_id: str) -> Classification:
    return Classification(
        intent="other" if member_id == "10006" else "fee_refund",
        language="es" if member_id == "10007" else "en",
        fee_date=None,
        first_name="Maria",
        suspicious_instructions=member_id == "10008",
        confidence=0.95,
    )


async def fake_classify(
    conversation: ConversationInfo, today: date
) -> tuple[Classification, Usage]:
    return classification(conversation.member_id), USAGE


async def fake_draft(brief: ReplyBrief, tone_policy: str) -> tuple[str, Usage]:
    return f"Hi {brief.first_name}, {brief.what_we_do}\n\nMember Services", USAGE


async def unavailable(*args: Any) -> Any:
    raise LLMUnavailable("The language model took too long to answer.")


def case_id(member_id: str) -> int:
    with Session(get_engine()) as session:
        return session.scalars(
            select(Case.id)
            .join(Conversation, Conversation.id == Case.conversation_id)
            .where(Conversation.member_id == member_id, Conversation.status != "closed")
        ).one()


def case(member_id: str) -> Case:
    with Session(get_engine()) as session:
        return session.get_one(Case, case_id(member_id))


@pytest.fixture
def fake_llm(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(graph, "classify", fake_classify)
    monkeypatch.setattr(graph, "draft_reply", fake_draft)


@pytest.mark.parametrize(
    ("member_id", "outcome", "status", "policy"),
    [
        ("10001", "refund", "ready", "fee-refund-eligibility"),
        ("10002", "no_refund", "ready", "refund-limit"),
        ("10003", "no_refund", "ready", "fee-refund-eligibility"),
        ("10004", "escalate", "ready", "staff-authority"),
        ("10005", "ask_customer", "needs_info", None),
        ("10006", "manual_review", "needs_review", None),
        ("10007", "refund", "ready", "fee-refund-eligibility"),
        ("10008", "no_refund", "ready", "fee-refund-eligibility"),
        ("10009", "no_refund", "ready", "good-standing"),
        ("10010", "refund", "ready", "fee-refund-eligibility"),
    ],
)
async def test_every_scenario(
    fake_llm: None, member_id: str, outcome: str, status: str, policy: str | None
) -> None:
    result = await graph.run_case(case_id(member_id))

    assert result["outcome"] == outcome
    assert (result["policy"] or {}).get("slug") == policy
    assert case(member_id).status == status
    assert case(member_id).recommendation == result


async def test_refund_recommendation_has_evidence_and_a_draft(fake_llm: None) -> None:
    result = await graph.run_case(case_id("10001"))

    assert result["amount"] == "35.00"
    assert result["fee"]["caused_by_posting_order"] is True
    assert [t["is_fee"] for t in result["fee"]["transactions"]] == [False, True, False]
    assert "account_number" not in result["fee"]["transactions"][0]
    assert result["policy"]["quote"]
    assert "$35.00 fee" in result["draft"]
    assert result["cost_usd"] != "0"


async def test_injection_is_flagged_and_ignored(fake_llm: None) -> None:
    result = await graph.run_case(case_id("10008"))

    assert result["outcome"] == "no_refund"
    assert result["flags"] == [graph.INJECTION_FLAG]
    assert "500" not in (result["draft"] or "")


async def test_each_step_is_logged(fake_llm: None) -> None:
    result = await graph.run_case(case_id("10001"))

    with Session(get_engine()) as session:
        steps = session.scalars(
            select(AgentRun.step).where(AgentRun.run_id == result["run_id"]).order_by(AgentRun.id)
        ).all()
    assert steps == [
        "classify",
        "gather_evidence",
        "analyze_fee",
        "apply_policy",
        "draft_reply",
        "finish",
    ]


async def test_model_down_still_runs_the_rules(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(graph, "classify", unavailable)

    result = await graph.run_case(case_id("10001"))

    assert result["outcome"] == "refund"
    assert result["draft"] is None
    assert "language model isn't available" in result["draft_note"]
    assert "took too long" in result["review_reasons"][0]
    assert case("10001").status == "needs_review"


async def test_drafter_failure_keeps_the_recommendation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(graph, "classify", fake_classify)
    monkeypatch.setattr(graph, "draft_reply", unavailable)

    result = await graph.run_case(case_id("10001"))

    assert result["outcome"] == "refund"
    assert result["draft"] is None
    assert "The recommendation above still stands" in result["draft_note"]
    assert case("10001").status == "ready"


async def test_invented_amount_in_draft_is_discarded(monkeypatch: pytest.MonkeyPatch) -> None:
    async def greedy_draft(brief: ReplyBrief, tone_policy: str) -> tuple[str, Usage]:
        return "Hi, we refunded $500.00 to your account.", USAGE

    monkeypatch.setattr(graph, "classify", fake_classify)
    monkeypatch.setattr(graph, "draft_reply", greedy_draft)

    result = await graph.run_case(case_id("10001"))

    assert result["draft"] is None
    assert "500.00" in result["draft_note"]


async def test_a_case_already_running_is_rejected(fake_llm: None) -> None:
    cid = case_id("10003")
    with Session(get_engine()) as session, session.begin():
        session.get_one(Case, cid).status = "running"

    with pytest.raises(Conflict):
        await graph.run_case(cid)

    with Session(get_engine()) as session, session.begin():
        session.get_one(Case, cid).status = "new"


async def test_missing_case() -> None:
    with pytest.raises(NotFound):
        await graph.run_case(99999)


async def test_stream_sends_each_step_then_the_result(fake_llm: None) -> None:
    events = [e async for e in graph.stream_case(case_id("10001"))]

    steps = [e["step"] for e in events if e["event"] == "step"]
    assert steps == [
        "classify",
        "gather_evidence",
        "analyze_fee",
        "apply_policy",
        "draft_reply",
        "finish",
    ]
    assert events[-1]["event"] == "done"
    assert events[-1]["result"]["outcome"] == "refund"


async def test_run_finishes_when_the_listener_leaves(fake_llm: None) -> None:
    cid = case_id("10003")
    events = graph.stream_case(cid)

    first = await anext(events)
    await events.aclose()  # the browser tab was closed
    await asyncio.gather(*graph._RUNNING)

    assert first == {"event": "step", "step": "classify"}
    assert case("10003").status == "ready"
