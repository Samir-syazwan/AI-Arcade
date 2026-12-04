"""One error shape for every failure: {"error": {"code": ..., "message": ...}}.

Never a stack trace, never the submitted input (it may contain a password).
"""
from __future__ import annotations

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from shared.logs import log_event


class ApiError(HTTPException):
    def __init__(self, status: int, code: str, message: str, headers: dict | None = None):
        super().__init__(status_code=status, detail=message, headers=headers)
        self.code = code


_CODES = {
    400: "bad_request", 401: "not_signed_in", 403: "forbidden", 404: "not_found",
    405: "method_not_allowed", 409: "conflict", 413: "too_large", 422: "invalid",
    429: "rate_limited", 502: "bad_gateway", 503: "unavailable", 504: "timeout",
}


def error_body(code: str, message: str) -> dict:
    return {"error": {"code": code, "message": message}}


def install(app: FastAPI) -> None:
    from gateway.accounts import AccountError

    @app.exception_handler(AccountError)
    async def _account(_: Request, exc: AccountError):
        return JSONResponse(error_body(exc.code, exc.message), status_code=exc.status)

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException):
        code = getattr(exc, "code", None) or _CODES.get(exc.status_code, "error")
        message = exc.detail if isinstance(exc.detail, str) else "Request failed."
        return JSONResponse(error_body(code, message), status_code=exc.status_code, headers=exc.headers)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError):
        # Name the fields only. FastAPI's default echoes the input, which can be a password.
        fields = sorted({".".join(str(p) for p in e.get("loc", [])[1:]) or "body" for e in exc.errors()})
        log_event("INFO", "request_rejected", reason="validation", fields=",".join(fields))
        return JSONResponse(
            error_body("invalid", "Some fields are missing or invalid: " + ", ".join(fields)),
            status_code=422,
        )

    @app.exception_handler(Exception)
    async def _crash(_: Request, exc: Exception):
        log_event("ERROR", "unhandled_error", error=type(exc).__name__)
        return JSONResponse(error_body("server_error", "Something went wrong. Please try again."), status_code=500)
