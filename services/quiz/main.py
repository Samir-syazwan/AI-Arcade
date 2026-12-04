"""Quiz Showdown service. Listens on 127.0.0.1 and trusts only the gateway.

Run from the repository root (PYTHONPATH must include the repo root and services/):
    uvicorn quiz.main:app --host 127.0.0.1 --port 8303 --no-access-log
Developer page (watch the agents work):
    cd services/quiz && adk web .
"""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

from quiz import rules
from quiz.engine import GameError, Games
from shared import logs
from shared.arcade import from_gateway, internal_secret

STATE: dict = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    internal_secret()
    STATE["games"] = Games()
    logs.log_event("INFO", "service_started")
    yield
    STATE.clear()


logs.configure("quiz")
app = FastAPI(title="Quiz Showdown", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


def games() -> Games:
    return STATE["games"]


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


@app.exception_handler(GameError)
async def _game_error(_: Request, exc: GameError):
    logs.log_event("WARNING" if exc.status in (403, 404) else "INFO", "request_rejected", game="quiz",
                   reason=exc.code, status=exc.status)
    return _error(exc.status, exc.code, exc.message)


@app.exception_handler(StarletteHTTPException)
async def _http_error(_: Request, exc: StarletteHTTPException):
    if exc.status_code == 403:  # no or wrong internal secret: something bypassed the gateway
        logs.log_event("WARNING", "request_rejected", game="quiz", reason="forbidden", status=403)
    return _error(exc.status_code, "forbidden" if exc.status_code == 403 else "error", str(exc.detail))


@app.exception_handler(RequestValidationError)
async def _validation(_: Request, exc: RequestValidationError):
    fields = sorted({".".join(str(p) for p in e.get("loc", [])[1:]) or "body" for e in exc.errors()})
    logs.log_event("INFO", "request_rejected", game="quiz", reason="invalid", status=422, fields=",".join(fields))
    return _error(422, "invalid", "Some fields are missing or invalid: " + ", ".join(fields))


@app.exception_handler(Exception)
async def _crash(_: Request, exc: Exception):
    logs.log_event("ERROR", "unhandled_error", game="quiz", error=type(exc).__name__)
    return _error(500, "server_error", "Something went wrong. Please try again.")


class NewGameBody(BaseModel):
    # Optional: no topic (or no body at all) picks one of the suggested topics, like "Surprise me".
    topic: str | None = Field(default=None, max_length=100)


class AnswerBody(BaseModel):
    choice: int = Field(ge=0, le=3, strict=True)


@app.get("/health")
def health() -> dict:
    return {"ok": True, "service": "quiz"}


@app.get("/topics")
def topics(_: str = Depends(from_gateway)) -> dict:
    return {"topics": rules.SUGGESTED_TOPICS}


@app.post("/games", status_code=201)
async def new_game(body: NewGameBody | None = None, player: str = Depends(from_gateway)) -> dict:
    topic = body.topic if body is not None and body.topic is not None else rules.surprise_topic()
    return await games().create(player, topic)


@app.get("/games/{game_id}")
async def get_game(game_id: str, player: str = Depends(from_gateway)) -> dict:
    return await games().get(game_id, player)


@app.post("/games/{game_id}/next")
async def next_round(game_id: str, player: str = Depends(from_gateway)) -> dict:
    return await games().next(game_id, player)


@app.post("/games/{game_id}/answer")
async def answer(game_id: str, body: AnswerBody, player: str = Depends(from_gateway)) -> dict:
    return await games().answer(game_id, player, body.choice)
