"""Midnight Mansion service. Listens on 127.0.0.1 and trusts only the gateway.

Run from the repository root (PYTHONPATH must include the repo root and services/):
    uvicorn mystery.main:app --host 127.0.0.1 --port 8301 --no-access-log
"""
from __future__ import annotations

import json
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

from mystery.games import GameError, Games
from shared import logs
from shared.arcade import from_gateway, internal_secret

STATE: dict = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    internal_secret()  # stop at start-up if the shared secret is missing
    STATE["games"] = Games()
    logs.log_event("INFO", "service_started")
    yield
    STATE.pop("games").close()


logs.configure("mystery")
app = FastAPI(title="Midnight Mansion", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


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
    logs.log_event("WARNING" if exc.status in (403, 404) else "INFO", "request_rejected", game="mystery",
                   reason=exc.code, status=exc.status)
    return _error(exc.status, exc.code, exc.message)


@app.exception_handler(StarletteHTTPException)
async def _http_error(_: Request, exc: StarletteHTTPException):
    if exc.status_code == 403:  # no or wrong internal secret: something bypassed the gateway
        logs.log_event("WARNING", "request_rejected", game="mystery", reason="forbidden", status=403)
    return _error(exc.status_code, "forbidden" if exc.status_code == 403 else "error", str(exc.detail))


@app.exception_handler(RequestValidationError)
async def _validation(_: Request, exc: RequestValidationError):
    fields = sorted({".".join(str(p) for p in e.get("loc", [])[1:]) or "body" for e in exc.errors()})
    logs.log_event("INFO", "request_rejected", game="mystery", reason="invalid", status=422, fields=",".join(fields))
    return _error(422, "invalid", "Some fields are missing or invalid: " + ", ".join(fields))


@app.exception_handler(Exception)
async def _crash(_: Request, exc: Exception):
    logs.log_event("ERROR", "unhandled_error", game="mystery", error=type(exc).__name__)
    return _error(500, "server_error", "Something went wrong. Please try again.")


class AskBody(BaseModel):
    suspect: str = Field(max_length=8)
    question: str = Field(max_length=2000)


class SearchBody(BaseModel):
    room: str = Field(max_length=32)


class FilesBody(BaseModel):
    query: str = Field(max_length=2000)


class AccuseBody(BaseModel):
    suspect: str = Field(max_length=8)
    weapon: str = Field(max_length=8)


class ConfirmBody(BaseModel):
    confirm: bool


def rid() -> str:
    return logs.REQUEST_ID.get()


@app.get("/health")
def health() -> dict:
    return {"ok": True, "service": "mystery"}


@app.post("/games", status_code=201)
def new_game(player: str = Depends(from_gateway)) -> dict:
    return games().create(player, rid())


@app.get("/games/{game_id}")
def get_game(game_id: str, player: str = Depends(from_gateway)) -> dict:
    return games().get(game_id, player)


@app.post("/games/{game_id}/ask")
def ask(game_id: str, body: AskBody, player: str = Depends(from_gateway)) -> dict:
    return games().act(game_id, player, {"action": "interrogate", **body.model_dump()}, rid())


@app.post("/games/{game_id}/ask/stream")
def ask_stream(game_id: str, body: AskBody, player: str = Depends(from_gateway)):
    """Suspect reply word by word, as newline-delimited JSON events."""
    events = games().stream_question(game_id, player, body.model_dump(), rid())
    return StreamingResponse((json.dumps(e) + "\n" for e in events), media_type="application/x-ndjson")


@app.post("/games/{game_id}/search")
def search(game_id: str, body: SearchBody, player: str = Depends(from_gateway)) -> dict:
    return games().act(game_id, player, {"action": "search_room", **body.model_dump()}, rid())


@app.post("/games/{game_id}/files")
def files(game_id: str, body: FilesBody, player: str = Depends(from_gateway)) -> dict:
    return games().act(game_id, player, {"action": "consult_files", **body.model_dump()}, rid())


@app.post("/games/{game_id}/accuse")
def accuse(game_id: str, body: AccuseBody, player: str = Depends(from_gateway)) -> dict:
    return games().act(game_id, player, {"action": "accuse", **body.model_dump()}, rid())


@app.post("/games/{game_id}/confirm")
def confirm(game_id: str, body: ConfirmBody, player: str = Depends(from_gateway)) -> dict:
    return games().confirm(game_id, player, body.confirm, rid())
