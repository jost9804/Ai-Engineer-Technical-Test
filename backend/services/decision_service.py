"""Staff decisions on a case. Safe to retry: the same Idempotency-Key gives the same answer.

Two things stop a double refund: the case row is locked while deciding, and the database
allows only one decision per case (and one per key).
"""

from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from agents.schemas import CaseRecommendation
from core.banking import usd
from core.errors import Conflict, NotFound, Unprocessable
from db.models import AuditLog, Case, Conversation, Decision, Message, Transaction
from db.session import get_engine
from services.refund_service import execute_refund

Action = Literal["approve", "edit", "reject"]


class RefundInfo(BaseModel):
    transaction_id: int
    amount: Decimal
    posting_ref: str
    account_label: str


class DecisionResult(BaseModel):
    case_id: int
    action: Action
    final_reply: str | None
    note: str | None
    staff_id: str
    refund: RefundInfo | None
    message: str
    decided_at: datetime


def _result(session: Session, decision: Decision) -> DecisionResult:
    case = session.get_one(Case, decision.case_id)
    rec = CaseRecommendation.model_validate(case.recommendation) if case.recommendation else None
    refund = None
    if decision.refund_transaction_id is not None:
        tx = session.get_one(Transaction, decision.refund_transaction_id)
        refund = RefundInfo(
            transaction_id=tx.id,
            amount=tx.amount,
            posting_ref=tx.posting_ref,
            account_label=rec.fee.account_label if rec and rec.fee else "",
        )

    if refund:
        message = f"Refund of {usd(refund.amount)} posted to {refund.account_label}."
    elif decision.action != "reject" and rec and rec.outcome == "escalate":
        message = "Sent to a supervisor for approval. No refund was posted yet."
    elif decision.action == "reject":
        message = "Recommendation rejected. No refund was posted."
    else:
        message = "Decision saved. No refund was posted."
    if decision.final_reply:
        message += " The reply was sent to the member."

    return DecisionResult(
        case_id=decision.case_id,
        action=decision.action,
        final_reply=decision.final_reply,
        note=decision.note,
        staff_id=decision.staff_id,
        refund=refund,
        message=message,
        decided_at=decision.created_at,
    )


def _replay(session: Session, decision: Decision, case_id: int) -> DecisionResult:
    if decision.case_id != case_id:
        raise Conflict("This Idempotency-Key was already used for a different case.")
    return _result(session, decision)


def _by_key(session: Session, key: str) -> Decision | None:
    return session.scalar(select(Decision).where(Decision.idempotency_key == key))


def _final_reply(action: Action, reply: str | None, rec: CaseRecommendation) -> str | None:
    if action == "approve":
        if not rec.draft:
            raise Unprocessable(
                "There is no drafted reply to approve. Use edit and write the reply yourself."
            )
        return rec.draft
    if action == "edit":
        if not reply or not reply.strip():
            raise Unprocessable("Write the reply before sending it.")
        return reply.strip()
    return reply.strip() if reply and reply.strip() else None


def get_decision(session: Session, case_id: int) -> DecisionResult | None:
    decision = session.scalar(select(Decision).where(Decision.case_id == case_id))
    return _result(session, decision) if decision else None


def decide_case(
    case_id: int,
    action: Action,
    reply: str | None,
    note: str | None,
    idempotency_key: str,
    staff_id: str,
) -> DecisionResult:
    with Session(get_engine()) as session:
        try:
            with session.begin():
                existing = _by_key(session, idempotency_key)
                if existing:
                    return _replay(session, existing, case_id)

                case = session.get(Case, case_id, with_for_update=True)
                if case is None:
                    raise NotFound("We couldn't find that case.")
                # Read again after the lock: another request may have just decided it.
                prior = session.scalar(select(Decision).where(Decision.case_id == case_id))
                if prior:
                    if prior.idempotency_key == idempotency_key:
                        return _result(session, prior)
                    raise Conflict("This case was already decided.")
                if case.status == "running":
                    raise Conflict("This case is being analyzed right now. Wait for it to finish.")
                if not case.recommendation:
                    raise Conflict("Run the analysis before deciding on this case.")

                rec = CaseRecommendation.model_validate(case.recommendation)
                final_reply = _final_reply(action, reply, rec)

                refund = None
                if action in ("approve", "edit") and rec.outcome == "refund":
                    if rec.amount is None or rec.fee is None:
                        raise Conflict("The recommendation has no refund amount. Run it again.")
                    refund = execute_refund(
                        session,
                        case_id=case_id,
                        sub_account_id=rec.fee.sub_account_id,
                        amount=rec.amount,
                        staff_id=staff_id,
                    )

                decision = Decision(
                    case_id=case_id,
                    action=action,
                    final_reply=final_reply,
                    staff_id=staff_id,
                    note=note,
                    idempotency_key=idempotency_key,
                    refund_transaction_id=refund.id if refund else None,
                )
                session.add(decision)

                conversation = session.get_one(Conversation, case.conversation_id)
                if final_reply:
                    session.add(
                        Message(
                            conversation_id=conversation.id,
                            author_id=staff_id,
                            body=final_reply,
                            created_at=datetime.now(UTC),
                        )
                    )
                    conversation.status = "waiting_for_member"
                else:
                    conversation.status = "read_by_bank"
                case.status = "decided"
                session.add(
                    AuditLog(
                        actor=staff_id,
                        action=f"decision.{action}",
                        case_id=case_id,
                        details={
                            "idempotency_key": idempotency_key,
                            "recommended": rec.outcome.value,
                            "refund_transaction_id": refund.id if refund else None,
                            "note": note,
                        },
                    )
                )
                session.flush()
                return _result(session, decision)
        except IntegrityError:
            # Lost a race with a request that used the same key or decided the same case.
            with Session(get_engine()) as retry:
                existing = _by_key(retry, idempotency_key)
                if existing:
                    return _replay(retry, existing, case_id)
            raise Conflict("This case was already decided.") from None
