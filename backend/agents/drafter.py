"""Writes the reply staff will review.

The model only gets the facts it needs to write: first name, language, what happened and
what we are doing. It never sees the member's message, account numbers or the ledger, so
it can't be steered by the message or leak data it was never given.
"""

from datetime import date

from pydantic import BaseModel

from agents.llm import Usage, complete
from agents.rules import FeeDay, Outcome, Recommendation
from core.banking import usd
from core.config import get_settings

LANGUAGES = {"en": "English", "es": "Spanish"}

SYSTEM_PROMPT = """\
You write short replies from a credit union to one of its members. A staff member reviews \
every reply before it is sent.

Follow this policy:
<policy>
{tone_policy}
</policy>

Use only the facts you are given. Do not add amounts, dates, promises or account details \
that are not in the facts. Write only the reply, with no subject line, and sign it as \
"Member Services"."""


class ReplyBrief(BaseModel):
    language: str
    first_name: str | None
    what_happened: str
    what_we_do: str

    def facts(self) -> str:
        name = self.first_name or "unknown, greet them without a name"
        return (
            f"- Member's first name: {name}\n"
            f"- What happened: {self.what_happened}\n"
            f"- What we are doing: {self.what_we_do}\n"
            f"- Write the reply in {LANGUAGES.get(self.language, 'English')}."
        )


def _day(d: date) -> str:
    return f"{d:%B %-d}"


def _member_reason(rec: Recommendation, fee_day: FeeDay) -> str:
    if rec.policy_slug == "refund-limit":
        return (
            f"We have already refunded this type of fee {get_settings().max_refunds_per_year} "
            "times in the last 12 months, which is the most our policy allows."
        )
    if rec.policy_slug == "good-standing":
        return (
            "A loan payment was late in the last 90 days, and we can only refund fees on "
            "accounts that are up to date."
        )
    return fee_day.explanation


def build_brief(
    rec: Recommendation,
    fee_day: FeeDay | None,
    fee_days: list[FeeDay],
    first_name: str | None,
    language: str,
) -> ReplyBrief | None:
    """The facts for the reply, or None when there is nothing to tell the member yet."""

    def brief(what_happened: str, what_we_do: str) -> ReplyBrief:
        return ReplyBrief(
            language=language,
            first_name=first_name,
            what_happened=what_happened,
            what_we_do=what_we_do,
        )

    if rec.outcome == Outcome.ASK_CUSTOMER:
        days = ", ".join(f"{_day(d.date)} ({usd(d.total_fee)})" for d in fee_days)
        return brief(
            f"We see more than one overdraft fee in the last 30 days: {days}.",
            "Ask which of these fees they would like us to review.",
        )
    if fee_day is None or rec.outcome == Outcome.MANUAL_REVIEW:
        return None
    if rec.outcome == Outcome.REFUND and rec.amount is not None:
        return brief(
            fee_day.explanation,
            f"We refunded the {usd(rec.amount)} fee from {_day(fee_day.date)} to the "
            f"{fee_day.account_label} account.",
        )
    if rec.outcome == Outcome.ESCALATE and rec.amount is not None:
        return brief(
            fee_day.explanation,
            f"A supervisor is reviewing a {usd(rec.amount)} refund for the fees from "
            f"{_day(fee_day.date)}, and we will confirm soon.",
        )
    return brief(_member_reason(rec, fee_day), "We can't refund this fee.")


async def draft_reply(brief: ReplyBrief, tone_policy: str) -> tuple[str, Usage]:
    return await complete(
        model=get_settings().drafter_model,
        system=SYSTEM_PROMPT.format(tone_policy=tone_policy),
        user=f"Facts:\n{brief.facts()}",
    )
