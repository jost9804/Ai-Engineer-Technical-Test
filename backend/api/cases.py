from typing import Annotated, Any, Literal

from fastapi import APIRouter, Header, Request
from pydantic import BaseModel, ConfigDict, Field

from agents.graph import run_case
from api.limits import limiter
from core.config import get_settings
from core.errors import AppError
from services.case_service import CaseDetail, CaseSummary, get_case, list_cases
from services.decision_service import DecisionResult, decide_case

router = APIRouter(prefix="/cases", tags=["cases"])

# There is no login in this exercise; the screen sends the staff ID in a header.
DEFAULT_STAFF_ID = "S001"


class DecisionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["approve", "edit", "reject"]
    reply: str | None = Field(default=None, max_length=5000)
    note: str | None = Field(default=None, max_length=1000)


@router.get("")
def cases() -> list[CaseSummary]:
    return list_cases()


@router.get("/{case_id}")
def case_detail(case_id: int) -> CaseDetail:
    return get_case(case_id)


@router.post("/{case_id}/run")
@limiter.limit(get_settings().rate_limit_run)
async def run(request: Request, case_id: int) -> dict[str, Any]:
    return await run_case(case_id)


@router.post("/{case_id}/decision")
def decision(
    case_id: int,
    body: DecisionIn,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
    staff_id: Annotated[str, Header(alias="X-Staff-Id", max_length=20)] = DEFAULT_STAFF_ID,
) -> DecisionResult:
    if not idempotency_key or not 8 <= len(idempotency_key) <= 100:
        raise AppError(
            "Add an Idempotency-Key header (8 to 100 characters) so the decision "
            "can't be applied twice."
        )
    return decide_case(case_id, body.action, body.reply, body.note, idempotency_key, staff_id)
