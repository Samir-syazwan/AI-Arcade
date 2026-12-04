"""Fridge Wars service. Listens on 127.0.0.1 and trusts only the gateway.

Run from the repository root (PYTHONPATH must include the repo root and services/):
    uvicorn kitchen.main:app --host 127.0.0.1 --port 8302 --no-access-log
"""
from __future__ import annotations

import logging
import sys
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator
from starlette.exceptions import HTTPException as StarletteHTTPException

from kitchen.jobs import JobError, Jobs  # imports CrewAI with telemetry disabled
from shared import logs
from shared.arcade import from_gateway, internal_secret

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # CrewAI may print non-ASCII on Windows
logging.getLogger("crewai").setLevel(logging.ERROR)

STATE: dict = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    internal_secret()
    STATE["jobs"] = Jobs()
    logs.log_event("INFO", "service_started")
    yield
    STATE.pop("jobs").close()


logs.configure("kitchen")
app = FastAPI(title="Fridge Wars", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


def jobs() -> Jobs:
    return STATE["jobs"]


@app.middleware("http")
async def request_id(request: Request, call_next):
    rid = request.headers.get("x-request-id", "")
    token = logs.REQUEST_ID.set(rid if rid.startswith("req_") and len(rid) <= 40 else logs.new_request_id())
    try:
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response
    finally:
        logs.REQUEST_ID.reset(token)


def _error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status)


@app.exception_handler(JobError)
async def _job_error(_: Request, exc: JobError):
    logs.log_event("WARNING" if exc.status in (403, 404) else "INFO", "request_rejected", game="kitchen",
                   reason=exc.code, status=exc.status)
    return _error(exc.status, exc.code, exc.message)


@app.exception_handler(StarletteHTTPException)
async def _http_error(_: Request, exc: StarletteHTTPException):
    if exc.status_code == 403:  # no or wrong internal secret: something bypassed the gateway
        logs.log_event("WARNING", "request_rejected", game="kitchen", reason="forbidden", status=403)
    return _error(exc.status_code, "forbidden" if exc.status_code == 403 else "error", str(exc.detail))


@app.exception_handler(RequestValidationError)
async def _validation(_: Request, exc: RequestValidationError):
    fields = sorted({".".join(str(p) for p in e.get("loc", [])[1:]) or "body" for e in exc.errors()})
    logs.log_event("INFO", "request_rejected", game="kitchen", reason="invalid", status=422, fields=",".join(fields))
    return _error(422, "invalid", "Some fields are missing or invalid: " + ", ".join(fields))


@app.exception_handler(Exception)
async def _crash(_: Request, exc: Exception):
    logs.log_event("ERROR", "unhandled_error", game="kitchen", error=type(exc).__name__)
    return _error(500, "server_error", "Something went wrong. Please try again.")


def _split(value):
    """Accept a list or one comma-separated string."""
    if isinstance(value, str):
        return [p for p in value.split(",") if p.strip()]
    return value


class CookBody(BaseModel):
    ingredients: list[str] = Field(max_length=30)
    allergies: list[str] = Field(default_factory=list, max_length=12)

    _split_ingredients = field_validator("ingredients", mode="before")(_split)
    _split_allergies = field_validator("allergies", mode="before")(_split)

    @field_validator("ingredients", "allergies")
    @classmethod
    def _short(cls, v: list[str]) -> list[str]:
        return [s[:64] for s in v]


@app.get("/health")
def health() -> dict:
    return {"ok": True, "service": "kitchen"}


@app.post("/games", status_code=201)
def new_game(player: str = Depends(from_gateway)) -> dict:
    return jobs().create(player, logs.REQUEST_ID.get())


@app.get("/games/{game_id}")
def get_game(game_id: str, player: str = Depends(from_gateway)) -> dict:
    return jobs().get(game_id, player)


@app.post("/games/{game_id}/cook", status_code=202)
def cook(game_id: str, body: CookBody, player: str = Depends(from_gateway)) -> dict:
    return jobs().cook(game_id, player, body.ingredients, body.allergies, logs.REQUEST_ID.get())
