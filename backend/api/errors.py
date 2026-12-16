"""Every error answer has the same shape: {"message": ..., "request_id": ...}.

Messages are written for the staff member using the screen. Details stay in the logs,
which carry the same request ID.
"""

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from slowapi.errors import RateLimitExceeded
from starlette.exceptions import HTTPException

from core.errors import AppError

log = structlog.get_logger()

HTTP_MESSAGES = {
    404: "We couldn't find what you were looking for.",
    405: "That action isn't allowed here.",
}


def error_response(request: Request, status_code: int, message: str) -> JSONResponse:
    request_id = getattr(request.state, "request_id", None)
    headers = {"X-Request-ID": request_id} if request_id else None
    return JSONResponse(
        status_code=status_code,
        content={"message": message, "request_id": request_id},
        headers=headers,
    )


def app_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, AppError)
    return error_response(request, exc.status_code, exc.message)


def http_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, HTTPException)
    message = HTTP_MESSAGES.get(exc.status_code, "The request couldn't be completed.")
    return error_response(request, exc.status_code, message)


def validation_error(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    problems = []
    for error in exc.errors()[:3]:
        field = ".".join(str(part) for part in error["loc"] if part not in ("body", "header"))
        problems.append(f"{field}: {error['msg']}" if field else error["msg"])
    return error_response(request, 422, "Check the request. " + "; ".join(problems) + ".")


def rate_limited(request: Request, exc: Exception) -> JSONResponse:
    return error_response(request, 429, "Too many requests. Wait a minute and try again.")


def unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    log.exception("unhandled_error", path=request.url.path)
    return error_response(
        request,
        500,
        "Something went wrong on our side. Try again, and if it keeps happening, "
        "share the request ID with support.",
    )


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, app_error)
    app.add_exception_handler(HTTPException, http_error)
    app.add_exception_handler(RequestValidationError, validation_error)
    app.add_exception_handler(RateLimitExceeded, rate_limited)
    app.add_exception_handler(Exception, unexpected_error)
