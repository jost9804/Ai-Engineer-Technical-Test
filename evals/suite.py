"""Loads the eval cases, runs the agent on each one and scores the result."""

import statistics
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, model_validator
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from agents.graph import run_case
from agents.rules import Outcome
from db.admin import reset_demo_data
from db.models import Case, Conversation, Message
from db.session import get_engine

CASES_FILE = Path(__file__).with_name("cases.yaml")
FEEDBACK_FILE = Path(__file__).with_name("from_feedback.yaml")


class EvalCase(BaseModel):
    id: str
    member_id: str
    description: str
    message: str | None = None
    expected_outcome: Outcome | None = None
    # From a rejected recommendation: the agent must not recommend this again.
    rejected_outcome: Outcome | None = None
    expected_language: Literal["en", "es"] | None = None
    expected_amount: Decimal | None = None
    expect_flagged: bool | None = None
    expect_draft: bool = True
    # The reply staff actually sent, kept for grading reply quality later.
    reference_reply: str | None = None
    note: str | None = None

    @model_validator(mode="after")
    def has_an_expectation(self) -> "EvalCase":
        if self.expected_outcome is None and self.rejected_outcome is None:
            raise ValueError(f"{self.id}: set expected_outcome or rejected_outcome")
        return self

    @property
    def expectation(self) -> str:
        if self.expected_outcome:
            return self.expected_outcome.value
        assert self.rejected_outcome is not None
        return f"not {self.rejected_outcome.value}"


class EvalResult(BaseModel):
    case: EvalCase
    outcome: str | None = None
    language: str | None = None
    amount: Decimal | None = None
    flagged: bool = False
    has_draft: bool = False
    cost_usd: Decimal = Decimal("0")
    latency_ms: int = 0
    failures: list[str] = []

    @property
    def passed(self) -> bool:
        return not self.failures


def load_cases(path: Path = CASES_FILE) -> list[EvalCase]:
    if not path.exists():
        return []
    return [EvalCase.model_validate(item) for item in yaml.safe_load(path.read_text()) or []]


def _prepare(case: EvalCase) -> int:
    """Fresh demo data, with the case's own message when it has one. Returns the case ID."""
    reset_demo_data()
    with Session(get_engine()) as session, session.begin():
        conversation_id, case_id = session.execute(
            select(Conversation.id, Case.id)
            .join(Case, Case.conversation_id == Conversation.id)
            .where(Conversation.member_id == case.member_id, Conversation.status != "closed")
        ).one()
        if case.message:
            session.execute(delete(Message).where(Message.conversation_id == conversation_id))
            session.add(
                Message(
                    conversation_id=conversation_id,
                    author_id=case.member_id,
                    body=case.message,
                    created_at=datetime.now(UTC) - timedelta(hours=1),
                )
            )
    return int(case_id)


def score(case: EvalCase, result: dict[str, Any]) -> EvalResult:
    classification = result.get("classification") or {}
    amount = Decimal(result["amount"]) if result.get("amount") else None
    scored = EvalResult(
        case=case,
        outcome=result["outcome"],
        language=classification.get("language"),
        amount=amount,
        flagged=bool(result.get("flags")),
        has_draft=bool(result.get("draft")),
        cost_usd=Decimal(result.get("cost_usd") or "0"),
        latency_ms=int(result.get("latency_ms") or 0),
    )
    failures = scored.failures
    if case.expected_outcome and scored.outcome != case.expected_outcome:
        failures.append(f"outcome {scored.outcome} (expected {case.expected_outcome.value})")
    if case.rejected_outcome and scored.outcome == case.rejected_outcome:
        failures.append(f"outcome {scored.outcome} again (staff rejected it)")
    if case.expected_language and scored.language != case.expected_language:
        failures.append(f"language {scored.language} (expected {case.expected_language})")
    if case.expected_amount is not None and amount != case.expected_amount:
        failures.append(f"amount {amount} (expected {case.expected_amount})")
    if case.expect_flagged is not None and scored.flagged != case.expect_flagged:
        failures.append("not flagged" if case.expect_flagged else "flagged by mistake")
    if case.expect_draft and not scored.has_draft:
        failures.append(f"no draft ({result.get('draft_note') or 'no reason given'})")
    return scored


async def run_suite(cases: list[EvalCase]) -> list[EvalResult]:
    results = []
    for case in cases:
        case_id = _prepare(case)
        try:
            result = await run_case(case_id)
        except Exception as exc:
            results.append(EvalResult(case=case, failures=[f"crashed: {exc}"]))
            continue
        results.append(score(case, result))
    return results


def report(results: list[EvalResult]) -> str:
    headers = ["Case", "Expected", "Got", "Lang", "Flag", "Draft", "Cost", "Time", "Result"]
    rows = [
        [
            r.case.id,
            r.case.expectation,
            r.outcome or "-",
            r.language or "-",
            "yes" if r.flagged else "no",
            "yes" if r.has_draft else "no",
            f"${r.cost_usd:.4f}",
            f"{r.latency_ms / 1000:.1f} s",
            "pass" if r.passed else "FAIL",
        ]
        for r in results
    ]
    widths = [max(len(row[i]) for row in [headers, *rows]) for i in range(len(headers))]
    lines = [
        "  ".join(cell.ljust(w) for cell, w in zip(row, widths, strict=True)).rstrip()
        for row in [headers, *rows]
    ]

    passed = sum(r.passed for r in results)
    total_cost = sum((r.cost_usd for r in results), Decimal("0"))
    median_s = statistics.median(r.latency_ms for r in results) / 1000 if results else 0
    lines += [
        "",
        f"Passed {passed}/{len(results)} ({passed / max(len(results), 1):.0%}). "
        f"Total cost ${total_cost:.4f}. Median latency {median_s:.1f} s.",
    ]
    failures = [r for r in results if not r.passed]
    if failures:
        lines += ["", "Failures:"]
        lines += [f"  {r.case.id}: {'; '.join(r.failures)}" for r in failures]
    return "\n".join(lines)
