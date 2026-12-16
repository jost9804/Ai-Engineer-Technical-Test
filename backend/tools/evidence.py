"""Read-only data access used by the agent.

Every function connects with the agent's read-only database user by default. They return
plain pydantic models, never ORM objects, so nothing the agent holds can be written back.
"""

from datetime import date, timedelta

from sqlalchemy import Engine, select

from core.banking import LATE_FEE_MARKER, is_fee_refund
from db.models import Account, Conversation, Message, SubAccount, Transaction
from db.session import get_agent_engine
from tools.schemas import ConversationInfo, MessageInfo, SubAccountInfo, Tx


def _engine(engine: Engine | None) -> Engine:
    return engine or get_agent_engine()


def get_conversation(conversation_id: int, engine: Engine | None = None) -> ConversationInfo | None:
    with _engine(engine).connect() as conn:
        conv = conn.execute(
            select(Conversation).where(Conversation.id == conversation_id)
        ).one_or_none()
        if conv is None:
            return None
        rows = conn.execute(
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.created_at)
        ).all()
    return ConversationInfo(
        id=conv.id,
        member_id=conv.member_id,
        subject=conv.subject,
        status=conv.status,
        messages=[
            MessageInfo(
                author_id=m.author_id,
                body=m.body,
                created_at=m.created_at,
                from_member=m.author_id == conv.member_id,
            )
            for m in rows
        ],
    )


def get_member_accounts(member_id: str, engine: Engine | None = None) -> list[SubAccountInfo]:
    query = (
        select(
            SubAccount.id,
            Account.account_number,
            Account.is_primary,
            SubAccount.type,
            SubAccount.name,
            SubAccount.balance,
            SubAccount.available,
        )
        .join(Account, Account.id == SubAccount.account_id)
        .where(Account.member_id == member_id)
        .order_by(Account.is_primary.desc(), SubAccount.id)
    )
    with _engine(engine).connect() as conn:
        return [SubAccountInfo.model_validate(row._mapping) for row in conn.execute(query)]


def _transactions(member_id: str, since: date, engine: Engine | None) -> list[Tx]:
    query = (
        select(
            Transaction.id,
            Transaction.sub_account_id,
            Account.account_number,
            SubAccount.name.label("sub_account_name"),
            SubAccount.type.label("sub_account_type"),
            Transaction.date,
            Transaction.description,
            Transaction.amount,
            Transaction.balance_after,
            Transaction.posting_ref,
        )
        .join(SubAccount, SubAccount.id == Transaction.sub_account_id)
        .join(Account, Account.id == SubAccount.account_id)
        .where(Account.member_id == member_id, Transaction.date >= since)
        .order_by(Transaction.sub_account_id, Transaction.posting_ref)
    )
    with _engine(engine).connect() as conn:
        return [Tx.model_validate(row._mapping) for row in conn.execute(query)]


def get_recent_transactions(
    member_id: str, days: int = 30, today: date | None = None, engine: Engine | None = None
) -> list[Tx]:
    """Transactions of every account the member owns, in real posting order."""
    since = (today or date.today()) - timedelta(days=days)
    return _transactions(member_id, since, engine)


def get_refund_history(
    member_id: str, months: int = 12, today: date | None = None, engine: Engine | None = None
) -> list[Tx]:
    since = (today or date.today()) - timedelta(days=round(months * 365 / 12))
    return [
        t for t in _transactions(member_id, since, engine) if is_fee_refund(t.description, t.amount)
    ]


def is_in_good_standing(
    member_id: str, days: int = 90, today: date | None = None, engine: Engine | None = None
) -> bool:
    """A member is in good standing when no loan was charged a late fee recently."""
    since = (today or date.today()) - timedelta(days=days)
    return not any(
        t.sub_account_type == "LOAN" and LATE_FEE_MARKER in t.description.upper()
        for t in _transactions(member_id, since, engine)
    )
