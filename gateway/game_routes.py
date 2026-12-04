"""Game and leaderboard routes. The page talks only to these; game services stay private.

    GET|POST /api/games/{game}/{path}   -> forwarded if (method, path) is on the allow-list
    GET      /api/leaderboard/{game}    -> top players for that game only

There is deliberately no route that accepts a score. Results are taken from the
game service's reply as it passes through the gateway.
"""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy.orm import Session

from gateway import config, limits, proxy, results, security
from gateway.db import SessionLocal, User, get_db
from gateway.errors import ApiError
from shared.logs import REQUEST_ID

router = APIRouter(prefix="/api")


def _no_such(what: str = "game") -> ApiError:
    return ApiError(404, "not_found", f"No such {what}.")


def _record_in_new_session(user_id: str, game: str, result, game_id: str | None) -> None:
    db = SessionLocal()
    try:
        user = db.get(User, user_id)
        if user is not None:
            results.record_result(db, user, game, result, game_id)
    finally:
        db.close()


async def _relay_stream(chunks, user_id: str, game: str, game_id: str | None):
    """Pass NDJSON through untouched; remember the last game state to record a finish."""
    buffer, last_result = b"", None
    async for chunk in chunks:
        yield chunk
        buffer += chunk
        *lines, buffer = buffer.split(b"\n")
        for line in lines:
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if isinstance(event, dict) and event.get("type") == "state" and isinstance(event.get("game"), dict):
                last_result = event["game"].get("result", last_result)
    if last_result is not None:
        await run_in_threadpool(_record_in_new_session, user_id, game, last_result, game_id)


@router.api_route("/games/{game}/{path:path}", methods=["GET", "POST"])
async def play(game: str, path: str, request: Request, user: User = Depends(security.current_player),
               db: Session = Depends(get_db)):
    if game not in config.GAMES:
        raise _no_such()
    route = proxy.allowed(game, request.method, path)
    if route is None:
        raise _no_such("game action")

    rule = "new_game" if route.starts_game else ("poll" if request.method == "GET" else "action")
    limits.take(rule, user.id)
    if route.uses_model:
        limits.take_daily_model_action(user.id)

    body = await request.body()
    if len(body) > config.MAX_BODY_BYTES:
        raise ApiError(413, "too_large", "That request is too big.")
    if body:
        try:
            json.loads(body)
        except ValueError as exc:
            raise ApiError(400, "bad_json", "Send a JSON body.") from exc

    game_id = proxy.game_id_in(path)
    rid = REQUEST_ID.get()
    if route.stream:
        chunks = await proxy.open_stream(game, path, body, user.game_id, rid)
        return StreamingResponse(_relay_stream(chunks, user.id, game, game_id),
                                 media_type="application/x-ndjson")

    status, data = await proxy.forward(game, request.method, path, body, user.game_id, rid)
    if "result" in data:
        await run_in_threadpool(results.record_result, db, user, game, data["result"], game_id)
    return JSONResponse(data, status_code=status)


@router.get("/leaderboard/{game}")
def leaderboard(game: str, user: User = Depends(security.current_player), db: Session = Depends(get_db)) -> dict:
    if game not in config.GAMES:
        raise _no_such()
    limits.take("leaderboard", user.id)
    return results.board(db, game, user)
