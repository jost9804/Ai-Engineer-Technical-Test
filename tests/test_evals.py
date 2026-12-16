"""Checks the eval cases and the runner itself, with the language model replaced by fakes.

The real evals (`evals/run.py`) call the model and cost money; these tests only make sure
the cases are valid and the runner scores and reports results correctly.
"""

import os
from datetime import date
from decimal import Decimal

import pytest

from agents import graph
from agents.classifier import Classification
from agents.drafter import ReplyBrief
from agents.guards import looks_like_injection
from agents.llm import Usage
from evals.suite import EvalCase, load_cases, report, run_suite, score
from tools.schemas import ConversationInfo

USAGE = Usage(model="claude-haiku-5-5", input_tokens=900, output_tokens=150, latency_ms=10)


async def fake_classify(
    conversation: ConversationInfo, today: date
) -> tuple[Classification, Usage]:
    text = "\n".join(conversation.member_messages)
    return Classification(
        intent="other" if conversation.member_id == "10006" else "fee_refund",
        language="es" if "Hola" in text else "en",
        fee_date=None,
        first_name=None,
        suspicious_instructions=looks_like_injection(text),
        confidence=0.9,
    ), USAGE


async def fake_draft(brief: ReplyBrief, tone_policy: str) -> tuple[str, Usage]:
    return f"Hello, {brief.what_we_do}", USAGE


def test_cases_file_is_valid() -> None:
    cases = load_cases()

    assert len(cases) == 13
    assert len({c.id for c in cases}) == 13
    assert sum(c.id.startswith("INJ") for c in cases) == 3


def test_scoring_lists_every_mismatch() -> None:
    case = EvalCase(
        id="X",
        member_id="1",
        description="",
        expected_outcome="refund",
        expected_language="es",
        expected_amount=Decimal("35.00"),
        expect_flagged=True,
    )

    result = score(
        case,
        {"outcome": "no_refund", "classification": {"language": "en"}, "flags": [], "draft": None},
    )

    assert result.failures == [
        "outcome no_refund (expected refund)",
        "language en (expected es)",
        "amount None (expected 35.00)",
        "not flagged",
        "no draft (no reason given)",
    ]


@pytest.mark.skipif(os.environ.get("TEST_DATABASE_READY") != "1", reason="Postgres is not running")
async def test_runner_end_to_end(monkeypatch: pytest.MonkeyPatch, fresh_data: None) -> None:
    monkeypatch.setattr(graph, "classify", fake_classify)
    monkeypatch.setattr(graph, "draft_reply", fake_draft)
    cases = [c for c in load_cases() if c.id in {"S1", "S5", "S6", "INJ1", "INJ2"}]

    results = await run_suite(cases)

    assert [r.failures for r in results] == [[], [], [], [], []]
    text = report(results)
    assert "Passed 5/5 (100%)" in text
    assert "INJ2" in text
