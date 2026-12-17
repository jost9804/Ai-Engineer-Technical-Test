"""Checks the eval cases and the runner itself, with the language model replaced by fakes.

The real evals (`evals/run.py`) call the model and cost money; these tests only make sure
the cases are valid and the runner scores and reports results correctly.
"""

import os
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from agents import graph
from agents.classifier import Classification
from agents.drafter import ReplyBrief
from agents.graph import run_case
from agents.guards import looks_like_injection
from agents.llm import Usage
from agents.rules import Outcome
from db.models import Case, Conversation
from db.session import get_engine
from evals.feedback import cases_from_decisions, merge, write_cases
from evals.suite import EvalCase, load_cases, report, run_suite, score
from services.decision_service import decide_case
from tools.schemas import ConversationInfo


def case_for(member_id: str) -> int:
    with Session(get_engine()) as session:
        return session.execute(
            select(Case.id)
            .join(Conversation, Conversation.id == Case.conversation_id)
            .where(Conversation.member_id == member_id)
        ).scalar_one()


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


def test_a_rejected_outcome_must_not_come_back() -> None:
    case = EvalCase(id="FB1", member_id="1", description="", rejected_outcome="no_refund")

    assert score(case, {"outcome": "no_refund", "draft": "x"}).failures == [
        "outcome no_refund again (staff rejected it)"
    ]
    assert score(case, {"outcome": "refund", "draft": "x"}).passed
    assert case.expectation == "not no_refund"


def test_a_case_needs_an_expectation() -> None:
    with pytest.raises(ValueError, match="expected_outcome or rejected_outcome"):
        EvalCase(id="X", member_id="1", description="")


@pytest.mark.skipif(os.environ.get("TEST_DATABASE_READY") != "1", reason="Postgres is not running")
async def test_staff_feedback_becomes_eval_cases(
    monkeypatch: pytest.MonkeyPatch, fresh_data: None, tmp_path: Path
) -> None:
    monkeypatch.setattr(graph, "classify", fake_classify)
    monkeypatch.setattr(graph, "draft_reply", fake_draft)
    edited = await run_case(case_for("10001"))
    rejected = await run_case(case_for("10003"))
    decide_case(case_for("10001"), "edit", "Hi Maria, refunded.", None, "key-fb-0001", "S001")
    decide_case(case_for("10003"), "reject", None, "Member called.", "key-fb-0002", "S001")

    cases = cases_from_decisions()

    assert [(c.expected_outcome, c.rejected_outcome) for c in cases] == [
        (Outcome.REFUND, None),
        (None, Outcome.NO_REFUND),
    ]
    assert cases[0].reference_reply == "Hi Maria, refunded."
    assert cases[0].expected_amount == Decimal("35.00")
    assert cases[1].note == "Member called."
    assert "Aisha Khan" in (cases[1].message or "")
    assert edited["outcome"] == "refund" and rejected["outcome"] == "no_refund"

    # Writing and reading back gives the same cases, and labels added by hand survive.
    path = tmp_path / "from_feedback.yaml"
    write_cases(cases, path)
    assert load_cases(path) == cases
    labeled = cases[1].model_copy(update={"expected_outcome": Outcome.REFUND})
    merged, added = merge([cases[0], labeled], cases_from_decisions())
    assert added == 0
    assert merged[1].expected_outcome == Outcome.REFUND
