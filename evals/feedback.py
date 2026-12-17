"""Turns staff decisions that disagreed with the agent into eval cases.

- An edited reply means staff agreed with the decision but not with the words: the case
  keeps the expected decision and stores the reply staff sent as a reference.
- A rejected recommendation means the decision was wrong: the case checks that the agent
  doesn't recommend the same thing again, and is marked for someone to add the right one.

Cases already in the file are kept as they are, so labels added by hand survive the next
export.
"""

from pathlib import Path
from typing import Any

import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session

from agents.schemas import CaseRecommendation
from db.models import Case, Conversation, Decision
from db.session import get_engine
from evals.suite import FEEDBACK_FILE, EvalCase


def cases_from_decisions() -> list[EvalCase]:
    with Session(get_engine()) as session:
        rows = session.execute(
            select(Decision, Case, Conversation)
            .join(Case, Case.id == Decision.case_id)
            .join(Conversation, Conversation.id == Case.conversation_id)
            .where(Decision.action.in_(("edit", "reject")))
            .order_by(Decision.id)
        ).all()
        cases = []
        for decision, case, conversation in rows:
            if not case.recommendation:
                continue
            rec = CaseRecommendation.model_validate(case.recommendation)
            member_text = "\n\n".join(
                m.body
                for m in sorted(conversation.messages, key=lambda m: m.created_at)
                if m.author_id == conversation.member_id
            )
            common: dict[str, Any] = {
                "id": f"FB{decision.id}",
                "member_id": conversation.member_id,
                "message": member_text,
                "expected_language": rec.classification.language if rec.classification else None,
                "note": decision.note,
            }
            if decision.action == "edit":
                cases.append(
                    EvalCase(
                        **common,
                        description=f"Staff {decision.staff_id} edited the reply on case {case.id}",
                        expected_outcome=rec.outcome,
                        expected_amount=rec.amount,
                        reference_reply=decision.final_reply,
                    )
                )
            else:
                cases.append(
                    EvalCase(
                        **common,
                        description=f"Staff {decision.staff_id} rejected case {case.id}. "
                        "Add expected_outcome once someone decides the right answer.",
                        rejected_outcome=rec.outcome,
                        expect_draft=False,
                    )
                )
        return cases


def merge(existing: list[EvalCase], new: list[EvalCase]) -> tuple[list[EvalCase], int]:
    """Existing cases win, so hand-made labels are never overwritten."""
    known = {c.id for c in existing}
    added = [c for c in new if c.id not in known]
    return existing + added, len(added)


def write_cases(cases: list[EvalCase], path: Path = FEEDBACK_FILE) -> None:
    items = [c.model_dump(mode="json", exclude_defaults=True) for c in cases]
    header = "# Built from staff feedback by evals/export_feedback.py. Edit labels by hand.\n"
    path.write_text(header + yaml.safe_dump(items, sort_keys=False, allow_unicode=True))
