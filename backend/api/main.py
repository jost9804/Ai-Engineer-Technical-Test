import time
from collections.abc import Awaitable, Callable
from uuid import uuid4

import structlog
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi.middleware import SlowAPIMiddleware

from api.cases import router as cases_router
from api.errors import register_error_handlers
from api.limits import limiter
from core.config import get_settings
from core.logging import configure_logging
from db import session
from services.stats_service import Stats, get_stats

configure_logging()
log = structlog.get_logger()

app = FastAPI(title="Fee Refund Assistant")
app.state.limiter = limiter
register_error_handlers(app)
app.add_middleware(SlowAPIMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().cors_origins,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "Idempotency-Key", "X-Staff-Id", "X-Request-ID"],
    expose_headers=["X-Request-ID"],
)


@app.middleware("http")
async def request_id(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """Tag each request with an ID that shows up in the response and in every log line."""
    rid = request.headers.get("X-Request-ID") or str(uuid4())
    request.state.request_id = rid
    structlog.contextvars.clear_contextvars()
    structlog.contextvars.bind_contextvars(request_id=rid)
    started = time.perf_counter()
    response = await call_next(request)
    response.headers["X-Request-ID"] = rid
    log.info(
        "request",
        method=request.method,
        path=request.url.path,
        status=response.status_code,
        duration_ms=round((time.perf_counter() - started) * 1000),
    )
    return response


@app.get("/health")
def health() -> JSONResponse:
    db_ok = session.database_is_up()
    return JSONResponse(
        status_code=200 if db_ok else 503,
        content={"status": "ok" if db_ok else "degraded", "database": "ok" if db_ok else "down"},
    )


limiter.exempt(health)  # type: ignore[no-untyped-call]  # slowapi has no type hints
app.include_router(cases_router)


@app.get("/stats", tags=["stats"])
def stats() -> Stats:
    """How many analyses ran and what the language model cost."""
    return get_stats()
