"""Read models for the staff screen."""

from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from agents.rules import Outcome
from agents.schemas import CaseRecommendation
from core.banking import mask_account, usd
from core.errors import NotFound
from db.models import AgentRun, AuditLog, Case, Conversation
from db.session import get_engine
from services.decision_service import DecisionResult, get_decision
from tools.evidence import get_member_accounts

PREVIEW_LENGTH = 140


class CaseSummary(BaseModel):
    id: int
    member_id: str
    subject: str
    status: str
    outcome: Outcome | None
    amount: Decimal | None
    reason: str | None
    flagged: bool
    last_message: str
    last_message_at: datetime | None
    updated_at: datetime


class MessageView(BaseModel):
    author: Literal["member", "staff"]
    author_id: str
    body: str
    created_at: datetime


class AccountView(BaseModel):
    label: str
    type: str
    is_primary: bool
    balance: Decimal
    available: Decimal


class StepView(BaseModel):
    step: str
    status: str
    latency_ms: int | None
    input_tokens: int | None
    output_tokens: int | None
    cache_read_tokens: int | None
    cost_usd: Decimal | None
    error: str | None


class HistoryEntry(BaseModel):
    actor: str
    action: str
    summary: str
    created_at: datetime


class CaseDetail(BaseModel):
    id: int
    member_id: str
    subject: str
    status: str
    conversation_status: str
    reason: str | None
    messages: list[MessageView]
    accounts: list[AccountView]
    recommendation: CaseRecommendation | None
    decision: DecisionResult | None
    steps: list[StepView]
    history: list[HistoryEntry]
    created_at: datetime
    updated_at: datetime


OUTCOME_PHRASES = {
    Outcome.REFUND: "refund {amount}",
    Outcome.NO_REFUND: "no refund",
    Outcome.ESCALATE: "send to a supervisor ({amount})",
    Outcome.ASK_CUSTOMER: "ask the member which fee they mean",
    Outcome.MANUAL_REVIEW: "review by staff",
}


# Demo staff directory. In production this comes from the staff sign-in.
STAFF_NAMES = {"S001": "Luis"}


def staff_name(staff_id: str) -> str:
    return STAFF_NAMES.get(staff_id, "A staff member")


def describe(entry: AuditLog) -> str:
    """One plain sentence for each audit log entry."""
    d = entry.details or {}
    note = f' Note: "{d["note"]}"' if d.get("note") else ""
    match entry.action:
        case "agent.recommended":
            amount = usd(Decimal(d["amount"])) if d.get("amount") else ""
            phrase = OUTCOME_PHRASES[Outcome(d["outcome"])].format(amount=amount)
            flag = " The message tried to give instructions." if d.get("flagged") else ""
            return f"The assistant recommended: {phrase}.{flag}"
        case "agent.failed":
            return "The analysis failed and the case went to staff."
        case "refund.executed":
            return f"Refund of {usd(Decimal(d['amount']))} posted, reference {d['posting_ref']}."
        case "decision.approve":
            return f"{staff_name(entry.actor)} approved the recommendation.{note}"
        case "decision.edit":
            return f"{staff_name(entry.actor)} edited the reply and approved it.{note}"
        case "decision.reject":
            return f"{staff_name(entry.actor)} rejected the recommendation.{note}"
    return entry.action


def _recommendation(case: Case) -> CaseRecommendation | None:
    return CaseRecommendation.model_validate(case.recommendation) if case.recommendation else None


def list_cases() -> list[CaseSummary]:
    with Session(get_engine()) as session:
        rows = session.execute(
            select(Case, Conversation)
            .join(Conversation, Conversation.id == Case.conversation_id)
            .options(selectinload(Conversation.messages))
            .order_by(Case.id)
        ).all()
        summaries = []
        for case, conversation in rows:
            rec = _recommendation(case)
            member_messages = [
                m for m in conversation.messages if m.author_id == conversation.member_id
            ]
            last = max(member_messages, key=lambda m: m.created_at, default=None)
            summaries.append(
                CaseSummary(
                    id=case.id,
                    member_id=conversation.member_id,
                    subject=conversation.subject,
                    status=case.status,
                    outcome=rec.outcome if rec else None,
                    amount=rec.amount if rec else None,
                    reason=case.reason,
                    flagged=bool(rec and rec.flags),
                    last_message=last.body[:PREVIEW_LENGTH] if last else "",
                    last_message_at=last.created_at if last else None,
                    updated_at=case.updated_at,
                )
            )
        return summaries


def get_case(case_id: int) -> CaseDetail:
    with Session(get_engine()) as session:
        case = session.get(Case, case_id)
        if case is None:
            raise NotFound("We couldn't find that case.")
        conversation = session.get_one(Conversation, case.conversation_id)
        rec = _recommendation(case)
        steps = (
            session.scalars(
                select(AgentRun).where(AgentRun.run_id == rec.run_id).order_by(AgentRun.id)
            ).all()
            if rec
            else []
        )
        return CaseDetail(
            id=case.id,
            member_id=conversation.member_id,
            subject=conversation.subject,
            status=case.status,
            conversation_status=conversation.status,
            reason=case.reason,
            messages=[
                MessageView(
                    author="member" if m.author_id == conversation.member_id else "staff",
                    author_id=m.author_id,
                    body=m.body,
                    created_at=m.created_at,
                )
                for m in sorted(conversation.messages, key=lambda m: m.created_at)
            ],
            accounts=[
                AccountView(
                    label=f"{a.name} {mask_account(a.account_number)}",
                    type=a.type,
                    is_primary=a.is_primary,
                    balance=a.balance,
                    available=a.available,
                )
                for a in get_member_accounts(conversation.member_id)
            ],
            recommendation=rec,
            decision=get_decision(session, case.id),
            steps=[
                StepView(
                    step=s.step,
                    status=s.status,
                    latency_ms=s.latency_ms,
                    input_tokens=s.input_tokens,
                    output_tokens=s.output_tokens,
                    cache_read_tokens=s.cache_read_tokens,
                    cost_usd=s.cost_usd,
                    error=s.error,
                )
                for s in steps
            ],
            history=[
                HistoryEntry(
                    actor=e.actor, action=e.action, summary=describe(e), created_at=e.created_at
                )
                for e in session.scalars(
                    select(AuditLog).where(AuditLog.case_id == case.id).order_by(AuditLog.id)
                )
            ],
            created_at=case.created_at,
            updated_at=case.updated_at,
        )
