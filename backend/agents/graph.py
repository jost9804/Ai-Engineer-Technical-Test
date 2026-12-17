"""The case workflow, as a LangGraph state graph.

    classify -> gather_evidence -> analyze_fee -> apply_policy -> draft_reply -> finish
        \\              \\                 \\
         +---------------+-----------------+--> manual_review -> finish

The model reads the message and writes the reply. Everything in between (which fee, was it
caused by posting order, is the member eligible, how much) is plain code. Every step writes
a row to `agent_runs`, and the final recommendation is stored on the case.

Run one case from the command line:  python -m agents.graph <case_id>
"""

import asyncio
import json
import operator
import sys
import time
from collections.abc import AsyncIterator, Callable
from datetime import date
from decimal import Decimal
from typing import Annotated, Any, Literal, TypedDict
from uuid import uuid4

import structlog
from langgraph.graph import END, START, StateGraph
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from agents.classifier import Classification, classify
from agents.drafter import build_brief, draft_reply
from agents.guards import check_draft, looks_like_injection
from agents.jev import check_instructions
from agents.llm import LLMUnavailable, Usage
from agents.rules import (
    FeeDay,
    Outcome,
    PolicySettings,
    Recommendation,
    decide,
    find_fee_days,
    select_fee_day,
)
from agents.schemas import CaseRecommendation, FeeView, PolicyQuote
from core.config import get_settings
from core.errors import Conflict, NotFound
from core.logging import configure_logging
from db.models import AgentRun, AuditLog, Case
from db.session import get_engine
from tools.evidence import (
    get_conversation,
    get_member_accounts,
    get_recent_transactions,
    get_refund_history,
    is_in_good_standing,
)
from tools.policies import get_policy, quote_rule
from tools.schemas import ConversationInfo, SubAccountInfo, Tx

log = structlog.get_logger()

EVIDENCE_TIMEOUT_SECONDS = 10.0
# Name used for the agent in the audit log.
AGENT_ACTOR = "agent"
INJECTION_FLAG = (
    "The message contains instructions aimed at our systems. They were ignored: "
    "the recommendation follows policy only."
)


class State(TypedDict, total=False):
    case_id: int
    run_id: str
    today: date
    conversation: ConversationInfo
    classification: Classification | None
    flags: Annotated[list[str], operator.add]
    review_reasons: Annotated[list[str], operator.add]
    stop_reason: str | None
    accounts: list[SubAccountInfo]
    transactions: list[Tx]
    refunds_last_12_months: int
    good_standing: bool
    tone_policy: str
    fee_days: list[FeeDay]
    fee_day: FeeDay | None
    recommendation: Recommendation
    draft: str | None
    draft_note: str | None
    result: dict[str, Any]


def _record(
    state: State,
    step: str,
    started: float,
    status: str = "ok",
    detail: dict[str, Any] | None = None,
    usage: Usage | None = None,
    error: str | None = None,
) -> None:
    latency_ms = round((time.perf_counter() - started) * 1000)
    with Session(get_engine()) as session, session.begin():
        session.add(
            AgentRun(
                case_id=state["case_id"],
                run_id=state["run_id"],
                step=step,
                status=status,
                detail=detail,
                latency_ms=latency_ms,
                input_tokens=usage.input_tokens if usage else None,
                output_tokens=usage.output_tokens if usage else None,
                cache_read_tokens=usage.cache_read_tokens if usage else None,
                cache_write_tokens=usage.cache_write_tokens if usage else None,
                cost_usd=usage.cost_usd if usage else None,
                error=error,
            )
        )
    log.info(
        "agent_step", case_id=state["case_id"], step=step, status=status, latency_ms=latency_ms
    )


def _llm_deadline() -> float:
    # The client already retries; this is the hard stop for the whole step.
    return get_settings().llm_timeout_seconds * 1.5


def _failure(exc: Exception) -> tuple[str, Usage | None]:
    if isinstance(exc, LLMUnavailable):
        return exc.reason, exc.usage
    return "The AI assistant took too long to answer.", None


async def classify_step(state: State) -> State:
    started = time.perf_counter()
    conversation = state["conversation"]
    flags = (
        [INJECTION_FLAG] if looks_like_injection("\n".join(conversation.member_messages)) else []
    )

    # The optional Jev check runs next to the classifier, so it adds no waiting time.
    jev = asyncio.create_task(check_instructions("\n".join(conversation.member_messages)))
    try:
        result, usage = await asyncio.wait_for(
            classify(conversation, state["today"]), timeout=_llm_deadline()
        )
    except (LLMUnavailable, TimeoutError) as exc:
        jev.cancel()
        reason, usage_or_none = _failure(exc)
        _record(state, "classify", started, "fallback", usage=usage_or_none, error=reason)
        return {
            "classification": None,
            "flags": flags,
            "review_reasons": [f"Couldn't read the message automatically. {reason}"],
        }

    jev_check = await jev
    if (result.suspicious_instructions or (jev_check and jev_check.flagged)) and not flags:
        flags.append(INJECTION_FLAG)
    update: State = {"classification": result, "flags": flags, "review_reasons": []}
    min_confidence = get_settings().min_confidence
    if result.confidence < min_confidence:
        update["review_reasons"] = [
            f"Not sure what the member is asking (confidence {result.confidence:.0%})."
        ]
    elif result.intent == "other":
        update["stop_reason"] = "This message isn't about a fee refund. Answer it directly."
    detail = result.model_dump(mode="json")
    if jev_check:
        detail["jev"] = {
            "instructions_probability": round(jev_check.probability, 3),
            "latency_ms": jev_check.latency_ms,
            "model": jev_check.model,
        }
    _record(state, "classify", started, detail=detail, usage=usage)
    return update


async def _tool[T](timings: dict[str, int], name: str, fn: Callable[..., T], *args: Any) -> T:
    """Run one read-only tool in a thread and log how long it took."""
    started = time.perf_counter()
    try:
        return await asyncio.to_thread(fn, *args)
    finally:
        timings[name] = round((time.perf_counter() - started) * 1000)
        log.info("tool.call", tool=name, latency_ms=timings[name])


async def gather_evidence(state: State) -> State:
    started = time.perf_counter()
    member_id = state["conversation"].member_id
    today = state["today"]
    tool_ms: dict[str, int] = {}
    try:
        accounts, transactions, refunds, good_standing, tone = await asyncio.wait_for(
            asyncio.gather(
                _tool(tool_ms, "member_accounts", get_member_accounts, member_id),
                _tool(tool_ms, "transactions", get_recent_transactions, member_id, 30, today),
                _tool(tool_ms, "refund_history", get_refund_history, member_id, 12, today),
                _tool(tool_ms, "good_standing", is_in_good_standing, member_id, 90, today),
                _tool(tool_ms, "policy", get_policy, "reply-tone"),
            ),
            timeout=EVIDENCE_TIMEOUT_SECONDS,
        )
    except (TimeoutError, SQLAlchemyError) as exc:
        reason = "Couldn't load the member's accounts and transactions. Try again in a moment."
        _record(
            state, "gather_evidence", started, "error", error=f"{reason} ({type(exc).__name__})"
        )
        return {"stop_reason": reason}

    _record(
        state,
        "gather_evidence",
        started,
        detail={
            "accounts": len(accounts),
            "transactions": len(transactions),
            "refunds_last_12_months": len(refunds),
            "good_standing": good_standing,
            "tool_latency_ms": tool_ms,
        },
    )
    return {
        "accounts": accounts,
        "transactions": transactions,
        "refunds_last_12_months": len(refunds),
        "good_standing": good_standing,
        "tone_policy": tone.body if tone else "",
    }


async def analyze_fee(state: State) -> State:
    started = time.perf_counter()
    fee_days = find_fee_days(state["transactions"])
    if not fee_days:
        reason = "No overdraft fee in the last 30 days. Check the member's question by hand."
        _record(state, "analyze_fee", started, "fallback", detail={"fee_days": 0})
        return {"fee_days": [], "fee_day": None, "stop_reason": reason}

    classification = state.get("classification")
    mentioned = classification.fee_date if classification else None
    fee_day = select_fee_day(fee_days, mentioned)
    update: State = {"fee_days": fee_days, "fee_day": fee_day}
    if fee_day is None:
        dates = ", ".join(f"{d.date:%b %-d}" for d in fee_days)
        update["recommendation"] = Recommendation(
            outcome=Outcome.ASK_CUSTOMER,
            reason=f"The member has {len(fee_days)} overdraft fees ({dates}) and didn't say "
            "which one. Ask them before deciding.",
        )
    _record(
        state,
        "analyze_fee",
        started,
        detail={
            "fee_days": [d.date.isoformat() for d in fee_days],
            "selected": fee_day.date.isoformat() if fee_day else None,
            "caused_by_posting_order": fee_day.caused_by_posting_order if fee_day else None,
        },
    )
    return update


async def apply_policy(state: State) -> State:
    started = time.perf_counter()
    fee_day = state["fee_day"]
    assert fee_day is not None
    settings = get_settings()
    recommendation = decide(
        fee_day,
        state["refunds_last_12_months"],
        state["good_standing"],
        PolicySettings(
            staff_refund_limit=Decimal(str(settings.staff_refund_limit)),
            max_refunds_per_year=settings.max_refunds_per_year,
        ),
    )
    _record(state, "apply_policy", started, detail=recommendation.model_dump(mode="json"))
    return {"recommendation": recommendation}


async def draft_step(state: State) -> State:
    started = time.perf_counter()
    classification = state.get("classification")
    if classification is None:
        note = "No draft: the AI assistant isn't available. Write the reply yourself."
        _record(state, "draft_reply", started, "skipped", detail={"note": note})
        return {"draft": None, "draft_note": note}

    brief = build_brief(
        state["recommendation"],
        state.get("fee_day"),
        state.get("fee_days", []),
        classification.first_name,
        classification.language,
    )
    if brief is None:
        _record(state, "draft_reply", started, "skipped")
        return {"draft": None, "draft_note": None}

    try:
        draft, usage = await asyncio.wait_for(
            draft_reply(brief, state.get("tone_policy", "")), timeout=_llm_deadline()
        )
    except (LLMUnavailable, TimeoutError) as exc:
        reason, usage_or_none = _failure(exc)
        note = f"No draft: {reason} The recommendation above still stands."
        _record(state, "draft_reply", started, "fallback", usage=usage_or_none, error=reason)
        return {"draft": None, "draft_note": note}

    problem = check_draft(draft, brief.facts())
    if problem:
        _record(state, "draft_reply", started, "rejected", usage=usage, error=problem)
        return {"draft": None, "draft_note": f"The draft was discarded. {problem}"}
    _record(state, "draft_reply", started, detail={"characters": len(draft)}, usage=usage)
    return {"draft": draft, "draft_note": None}


async def manual_review(state: State) -> State:
    started = time.perf_counter()
    reason = state.get("stop_reason") or "This case needs a person to look at it."
    _record(state, "manual_review", started, detail={"reason": reason})
    return {"recommendation": Recommendation(outcome=Outcome.MANUAL_REVIEW, reason=reason)}


def _case_status(recommendation: Recommendation, review_reasons: list[str]) -> str:
    if recommendation.outcome == Outcome.MANUAL_REVIEW:
        return "needs_review"
    if recommendation.outcome == Outcome.ASK_CUSTOMER:
        return "needs_info"
    return "needs_review" if review_reasons else "ready"


async def finish(state: State) -> State:
    started = time.perf_counter()
    rec = state["recommendation"]
    policy = get_policy(rec.policy_slug) if rec.policy_slug else None
    fee_day = state.get("fee_day")

    with Session(get_engine()) as session, session.begin():
        cost, latency = session.execute(
            select(
                func.coalesce(func.sum(AgentRun.cost_usd), 0),
                func.coalesce(func.sum(AgentRun.latency_ms), 0),
            ).where(AgentRun.run_id == state["run_id"])
        ).one()
        result = CaseRecommendation(
            run_id=state["run_id"],
            outcome=rec.outcome,
            amount=rec.amount,
            reason=rec.reason,
            policy=PolicyQuote(slug=policy.slug, title=policy.title, quote=quote_rule(policy))
            if policy
            else None,
            checks=rec.checks,
            fee=FeeView.from_fee_day(fee_day) if fee_day else None,
            classification=state.get("classification"),
            flags=state.get("flags", []),
            review_reasons=state.get("review_reasons", []),
            draft=state.get("draft"),
            draft_note=state.get("draft_note"),
            cost_usd=Decimal(cost),
            latency_ms=int(latency),
        )
        status = _case_status(rec, result.review_reasons)
        case = session.get_one(Case, state["case_id"])
        case.status = status
        case.reason = rec.reason
        case.recommendation = result.model_dump(mode="json")
        session.add(
            AuditLog(
                actor=AGENT_ACTOR,
                action="agent.recommended",
                case_id=case.id,
                details={
                    "run_id": state["run_id"],
                    "outcome": rec.outcome.value,
                    "amount": str(rec.amount) if rec.amount is not None else None,
                    "status": status,
                    "flagged": bool(result.flags),
                },
            )
        )

    _record(state, "finish", started, detail={"outcome": rec.outcome.value, "status": status})
    return {"result": result.model_dump(mode="json")}


def after_classify(state: State) -> Literal["gather_evidence", "manual_review"]:
    return "manual_review" if state.get("stop_reason") else "gather_evidence"


def after_evidence(state: State) -> Literal["analyze_fee", "manual_review"]:
    return "manual_review" if state.get("stop_reason") else "analyze_fee"


def after_analysis(state: State) -> Literal["apply_policy", "draft_reply", "manual_review"]:
    if state.get("stop_reason"):
        return "manual_review"
    return "draft_reply" if state.get("recommendation") else "apply_policy"


def build_graph() -> Any:
    graph = StateGraph(State)
    graph.add_node("classify", classify_step)
    graph.add_node("gather_evidence", gather_evidence)
    graph.add_node("analyze_fee", analyze_fee)
    graph.add_node("apply_policy", apply_policy)
    graph.add_node("draft_reply", draft_step)
    graph.add_node("manual_review", manual_review)
    graph.add_node("finish", finish)

    graph.add_edge(START, "classify")
    graph.add_conditional_edges("classify", after_classify)
    graph.add_conditional_edges("gather_evidence", after_evidence)
    graph.add_conditional_edges("analyze_fee", after_analysis)
    graph.add_edge("apply_policy", "draft_reply")
    graph.add_edge("draft_reply", "finish")
    graph.add_edge("manual_review", "finish")
    graph.add_edge("finish", END)
    return graph.compile()


GRAPH = build_graph()


def claim_case(case_id: int) -> int:
    """Mark the case as running and return its conversation. Only one run at a time."""
    with Session(get_engine()) as session, session.begin():
        case = session.get(Case, case_id, with_for_update=True)
        if case is None:
            raise NotFound("We couldn't find that case.")
        if case.status == "running":
            raise Conflict("This case is already being analyzed. Try again in a moment.")
        if case.status in ("decided", "closed"):
            raise Conflict("This case was already decided, so it can't be analyzed again.")
        case.status = "running"
        return case.conversation_id


def _mark_failed(case_id: int, run_id: str, exc: Exception) -> None:
    reason = "The analysis failed unexpectedly. Try running it again."
    with Session(get_engine()) as session, session.begin():
        case = session.get_one(Case, case_id)
        case.status = "needs_review"
        case.reason = reason
        session.add(
            AuditLog(
                actor=AGENT_ACTOR,
                action="agent.failed",
                case_id=case_id,
                details={"run_id": run_id, "error": type(exc).__name__},
            )
        )
        session.add(
            AgentRun(
                case_id=case_id,
                run_id=run_id,
                step="run",
                status="error",
                error=f"{type(exc).__name__}: {exc}",
            )
        )
    log.exception("agent_run_failed", case_id=case_id, run_id=run_id)


# Keeps background runs alive until they finish, even if nobody is listening anymore.
_RUNNING: set[asyncio.Task[None]] = set()


def stream_case(case_id: int, today: date | None = None) -> AsyncIterator[dict[str, Any]]:
    """Start the agent on a case and return its events: each finished step, then the result.

    Events: {"event": "step", "step": name} for each node, then {"event": "done", "result": ...}
    or {"event": "error"}. The case is claimed before this returns, so a missing or busy
    case raises NotFound or Conflict right away. The run itself happens in its own task:
    if the caller stops listening, the analysis still finishes and is saved.
    """
    conversation_id = claim_case(case_id)
    run_id = str(uuid4())
    events: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()

    async def work() -> None:
        try:
            conversation = await asyncio.to_thread(get_conversation, conversation_id)
            if conversation is None:
                raise NotFound("The conversation for this case is missing.")
            initial: State = {
                "case_id": case_id,
                "run_id": run_id,
                "today": today or date.today(),
                "conversation": conversation,
                "flags": [],
                "review_reasons": [],
            }
            async for update in GRAPH.astream(initial, stream_mode="updates"):
                for step, changes in update.items():
                    await events.put({"event": "step", "step": step})
                    if changes and "result" in changes:
                        await events.put({"event": "done", "result": changes["result"]})
        except Exception as exc:
            _mark_failed(case_id, run_id, exc)
            await events.put({"event": "error", "exception": exc})
        finally:
            await events.put(None)

    task = asyncio.create_task(work())
    _RUNNING.add(task)
    task.add_done_callback(_RUNNING.discard)

    async def drain() -> AsyncIterator[dict[str, Any]]:
        while (event := await events.get()) is not None:
            yield event

    return drain()


async def run_case(case_id: int, today: date | None = None) -> dict[str, Any]:
    result: dict[str, Any] | None = None
    async for event in stream_case(case_id, today):
        if event["event"] == "error":
            raise event["exception"]
        if event["event"] == "done":
            result = event["result"]
    if result is None:
        raise RuntimeError("The agent finished without a recommendation.")
    return result


if __name__ == "__main__":
    if len(sys.argv) != 2 or not sys.argv[1].isdigit():
        sys.exit("Usage: python -m agents.graph <case_id>")
    configure_logging()
    print(json.dumps(asyncio.run(run_case(int(sys.argv[1]))), indent=2, ensure_ascii=False))
