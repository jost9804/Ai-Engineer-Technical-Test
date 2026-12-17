"""API tests against the test database, with the language model replaced by fakes."""

import json
import os
import re
from collections.abc import Iterator
from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from agents import graph
from agents.budget import spent_today
from agents.classifier import Classification
from agents.drafter import ReplyBrief
from agents.llm import Usage
from api.limits import limiter
from api.main import app
from core.banking import REFUND_DESCRIPTION
from db.models import AuditLog, Case, Conversation, SubAccount, Transaction
from db.session import get_engine
from tools.schemas import ConversationInfo

pytestmark = pytest.mark.skipif(
    os.environ.get("TEST_DATABASE_READY") != "1", reason="Postgres is not running"
)

USAGE = Usage(model="claude-haiku-5-5", input_tokens=500, output_tokens=100)


async def fake_classify(
    conversation: ConversationInfo, today: date
) -> tuple[Classification, Usage]:
    return Classification(
        intent="other" if conversation.member_id == "10006" else "fee_refund",
        language="en",
        fee_date=None,
        first_name="Maria",
        suspicious_instructions=False,
        confidence=0.95,
    ), USAGE


async def fake_draft(brief: ReplyBrief, tone_policy: str) -> tuple[str, Usage]:
    return f"Hi {brief.first_name}, {brief.what_we_do}\n\nMember Services", USAGE


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setattr(graph, "classify", fake_classify)
    monkeypatch.setattr(graph, "draft_reply", fake_draft)
    limiter.reset()
    with TestClient(app) as test_client:
        yield test_client


def case_id(member_id: str) -> int:
    with Session(get_engine()) as session:
        return session.scalars(
            select(Case.id)
            .join(Conversation, Conversation.id == Case.conversation_id)
            .where(Conversation.member_id == member_id, Conversation.status != "closed")
        ).one()


def refunds_for(member_id: str) -> int:
    with Session(get_engine()) as session:
        return (
            session.scalar(
                select(func.count())
                .select_from(Transaction)
                .join(SubAccount, SubAccount.id == Transaction.sub_account_id)
                .where(Transaction.description == REFUND_DESCRIPTION)
                .where(SubAccount.account.has(member_id=member_id))
            )
            or 0
        )


def decide(client: TestClient, cid: int, key: str, **body: object) -> dict[str, object]:
    response = client.post(f"/cases/{cid}/decision", json=body, headers={"Idempotency-Key": key})
    return {"status": response.status_code, **response.json()}


def test_health(client: TestClient) -> None:
    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}
    assert response.headers["X-Request-ID"]


def test_list_cases(client: TestClient) -> None:
    response = client.get("/cases")

    assert response.status_code == 200
    cases = response.json()
    assert len(cases) == 10
    assert {"id", "member_id", "status", "outcome", "last_message"} <= cases[0].keys()


def test_stats_add_up_the_cost_of_each_analysis(client: TestClient, fresh_data: None) -> None:
    client.post(f"/cases/{case_id('10001')}/run")
    client.post(f"/cases/{case_id('10003')}/run")

    stats = client.get("/stats").json()

    # The fake model reports 500 input and 100 output tokens on Haiku for each call.
    assert stats["analyses"] == 2
    assert Decimal(stats["total_cost_usd"]) == Decimal("0.0004")
    assert Decimal(stats["average_cost_usd"]) == Decimal("0.0002")


def test_spent_today_adds_up_todays_model_costs(client: TestClient, fresh_data: None) -> None:
    client.post(f"/cases/{case_id('10001')}/run")

    assert spent_today() == Decimal("0.0002")


def test_missing_case_gives_a_friendly_404(client: TestClient) -> None:
    response = client.get("/cases/99999", headers={"X-Request-ID": "req-test-1"})

    assert response.status_code == 404
    assert response.json() == {"message": "We couldn't find that case.", "request_id": "req-test-1"}
    assert response.headers["X-Request-ID"] == "req-test-1"


def test_unknown_route_uses_the_same_error_shape(client: TestClient) -> None:
    response = client.get("/nope")

    assert response.status_code == 404
    assert response.json()["message"] == "We couldn't find what you were looking for."


def test_run_then_read_the_case(client: TestClient, fresh_data: None) -> None:
    cid = case_id("10001")

    run = client.post(f"/cases/{cid}/run")
    detail = client.get(f"/cases/{cid}").json()

    assert run.status_code == 200
    assert run.json()["outcome"] == "refund"
    assert detail["status"] == "ready"
    assert detail["recommendation"]["amount"] == "35.00"
    assert all(re.search(r" ••\d{4}$", a["label"]) for a in detail["accounts"])
    assert [s["step"] for s in detail["steps"]][-1] == "finish"
    assert detail["messages"][0]["author"] == "member"


def read_events(text: str) -> list[tuple[str, dict[str, object]]]:
    events = []
    for block in text.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines())
        events.append((lines["event"], json.loads(lines["data"])))
    return events


def test_run_stream_sends_steps_then_the_result(client: TestClient, fresh_data: None) -> None:
    cid = case_id("10001")

    response = client.post(f"/cases/{cid}/run/stream")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = read_events(response.text)
    assert events[0] == ("step", {"step": "classify"})
    assert events[-1][0] == "done"
    assert events[-1][1]["outcome"] == "refund"
    assert client.get(f"/cases/{cid}").json()["status"] == "ready"


def test_run_stream_on_a_missing_case_is_a_json_404(client: TestClient) -> None:
    response = client.post("/cases/99999/run/stream")

    assert response.status_code == 404
    assert response.json()["message"] == "We couldn't find that case."


def test_run_on_a_running_case_is_409(client: TestClient, fresh_data: None) -> None:
    cid = case_id("10003")
    with Session(get_engine()) as session, session.begin():
        session.get_one(Case, cid).status = "running"

    response = client.post(f"/cases/{cid}/run")

    assert response.status_code == 409
    assert "already being analyzed" in response.json()["message"]


def test_double_decision_posts_a_single_refund(client: TestClient, fresh_data: None) -> None:
    cid = case_id("10001")
    client.post(f"/cases/{cid}/run")

    first = decide(client, cid, "key-approve-0001", action="approve")
    retry = decide(client, cid, "key-approve-0001", action="approve")
    other = decide(client, cid, "key-approve-0002", action="approve")

    assert first["status"] == 200
    assert first["refund"]["amount"] == "35.00"  # type: ignore[index]
    assert retry == first
    assert other["status"] == 409
    assert other["message"] == "This case was already decided."
    assert refunds_for("10001") == 1
    with Session(get_engine()) as session:
        actions = session.scalars(select(AuditLog.action).where(AuditLog.case_id == cid)).all()
    assert sorted(actions) == ["agent.recommended", "decision.approve", "refund.executed"]


def test_refund_updates_the_ledger(client: TestClient, fresh_data: None) -> None:
    cid = case_id("10001")
    client.post(f"/cases/{cid}/run")

    result = decide(client, cid, "key-ledger-0001", action="edit", reply="Hi Maria, done.")

    with Session(get_engine()) as session:
        tx = session.get_one(Transaction, result["refund"]["transaction_id"])  # type: ignore[index]
        sub_account = session.get_one(SubAccount, tx.sub_account_id)
        assert tx.amount == 35
        assert tx.posting_ref.startswith(f"{date.today():%Y%m%d}-")
        assert sub_account.balance == tx.balance_after
    detail = client.get(f"/cases/{cid}").json()
    assert detail["status"] == "decided"
    assert detail["conversation_status"] == "waiting_for_member"
    assert detail["messages"][-1] == {
        **detail["messages"][-1],
        "author": "staff",
        "body": "Hi Maria, done.",
    }


def test_reject_posts_no_refund(client: TestClient, fresh_data: None) -> None:
    cid = case_id("10001")
    client.post(f"/cases/{cid}/run")

    result = decide(client, cid, "key-reject-0001", action="reject", note="Member called.")

    assert result["status"] == 200
    assert result["refund"] is None
    assert refunds_for("10001") == 0


def test_history_tells_the_story_of_the_case(client: TestClient, fresh_data: None) -> None:
    cid = case_id("10001")
    client.post(f"/cases/{cid}/run")
    decide(client, cid, "key-history-01", action="approve")

    history = client.get(f"/cases/{cid}").json()["history"]

    assert [(h["actor"], h["action"]) for h in history] == [
        ("agent", "agent.recommended"),
        ("S001", "refund.executed"),
        ("S001", "decision.approve"),
    ]
    assert history[0]["summary"] == "The assistant recommended: refund $35.00."
    assert history[1]["summary"].startswith("Refund of $35.00 posted, reference ")
    assert history[2]["summary"] == "Staff S001 approved the recommendation."


def test_reject_note_is_in_the_history(client: TestClient, fresh_data: None) -> None:
    cid = case_id("10003")
    client.post(f"/cases/{cid}/run")
    decide(client, cid, "key-history-02", action="reject", note="Member called.")

    history = client.get(f"/cases/{cid}").json()["history"]

    assert (
        history[-1]["summary"] == 'Staff S001 rejected the recommendation. Note: "Member called."'
    )


def test_amount_cannot_be_sent_by_the_client(client: TestClient, fresh_data: None) -> None:
    cid = case_id("10001")
    client.post(f"/cases/{cid}/run")

    result = decide(client, cid, "key-amount-0001", action="approve", amount=500)

    assert result["status"] == 422
    assert "amount" in str(result["message"])
    assert refunds_for("10001") == 0


def test_decision_needs_an_idempotency_key(client: TestClient) -> None:
    response = client.post(f"/cases/{case_id('10001')}/decision", json={"action": "approve"})

    assert response.status_code == 400
    assert "Idempotency-Key" in response.json()["message"]


def test_decision_before_running_is_409(client: TestClient, fresh_data: None) -> None:
    result = decide(client, case_id("10001"), "key-early-0001", action="reject")

    assert result["status"] == 409
    assert "Run the analysis" in str(result["message"])


def test_run_is_rate_limited(client: TestClient, fresh_data: None) -> None:
    cid = case_id("10006")

    statuses = [client.post(f"/cases/{cid}/run").status_code for _ in range(6)]

    assert statuses == [200] * 5 + [429]
