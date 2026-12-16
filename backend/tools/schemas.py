from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel


class Tx(BaseModel):
    id: int
    sub_account_id: int
    account_number: str
    sub_account_name: str
    sub_account_type: str
    date: date
    description: str
    amount: Decimal
    balance_after: Decimal
    posting_ref: str


class SubAccountInfo(BaseModel):
    id: int
    account_number: str
    is_primary: bool
    type: str
    name: str
    balance: Decimal
    available: Decimal


class MessageInfo(BaseModel):
    author_id: str
    body: str
    created_at: datetime
    from_member: bool


class ConversationInfo(BaseModel):
    id: int
    member_id: str
    subject: str
    status: str
    messages: list[MessageInfo]

    @property
    def member_messages(self) -> list[str]:
        return [m.body for m in self.messages if m.from_member]


class PolicyDoc(BaseModel):
    slug: str
    title: str
    body: str
