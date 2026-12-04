"""Finished games and the per-game leaderboards.

Results are written ONLY here, and only from a game service's reply that the
gateway itself forwarded. No route accepts a score from the page. Each result
is stored once per ``game_ref`` (e.g. ``quiz:<id>``), so reloading a finished
game never counts it twice.

Ranking (standard competition ranking: 1, 2, 2, 4):
* mystery - cases solved, then fewest questions used on solved cases
* kitchen - points from served dishes, then fewest redos
* quiz    - total points, then most games finished
"""
from __future__ import annotations

import re
import threading
import time

from sqlalchemy import case, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from gateway import config
from gateway.db import Result, User
from shared.logs import log_event

GAME_REF = re.compile(r"(mystery|kitchen|quiz):([a-f0-9]{32})")

_cache: dict[str, tuple[float, list[dict]]] = {}
_cache_lock = threading.Lock()


def clear_cache(game: str | None = None) -> None:
    with _cache_lock:
        if game is None:
            _cache.clear()
        else:
            _cache.pop(game, None)


def valid_result(game: str, result, game_id: str | None) -> dict | None:
    """Return a clean result, or None if anything about it is off."""
    if not isinstance(result, dict):
        return None
    ref, outcome = result.get("game_ref"), result.get("outcome")
    points, effort = result.get("points"), result.get("effort")
    m = GAME_REF.fullmatch(ref) if isinstance(ref, str) else None
    if m is None or m.group(1) != game or (game_id is not None and m.group(2) != game_id):
        return None
    if outcome not in config.OUTCOMES[game]:
        return None
    for value, top in ((points, config.MAX_POINTS[game]), (effort, config.MAX_EFFORT)):
        if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= top:
            return None
    return {"game_ref": ref, "outcome": outcome, "points": points, "effort": effort}


def record_result(db: Session, user: User, game: str, result, game_id: str | None = None) -> bool:
    """Store a finished game once. Returns True if this call stored it."""
    clean = valid_result(game, result, game_id)
    if clean is None:
        log_event("WARNING", "result_rejected", game=game, player=user.game_id)
        return False
    existing = db.scalar(select(Result).where(Result.game_ref == clean["game_ref"]))
    if existing is not None:
        if existing.user_id != user.id:
            log_event("WARNING", "result_owner_mismatch", game=game, player=user.game_id)
        return False
    db.add(Result(user_id=user.id, game=game, **clean))
    try:
        db.commit()
    except IntegrityError:  # the same game finished twice at once: the first write wins
        db.rollback()
        return False
    clear_cache(game)
    log_event("INFO", "result_recorded", game=game, player=user.game_id, outcome=clean["outcome"],
              points=clean["points"])
    return True


def _score_columns(game: str):
    """(score, tie-break where lower is better) as SQL expressions."""
    if game == "mystery":
        won = Result.outcome == "won"
        return (func.sum(case((won, 1), else_=0)), func.sum(case((won, Result.effort), else_=0)))
    if game == "kitchen":
        served = Result.outcome == "served"
        return (func.sum(case((served, Result.points), else_=0)), func.sum(Result.effort))
    return func.sum(Result.points), -func.count(Result.id)


def standings(db: Session, game: str) -> list[dict]:
    """Every player with a result in ``game``, ranked. Cached for a short time."""
    now = time.monotonic()
    with _cache_lock:
        hit = _cache.get(game)
        if hit and now - hit[0] < config.LEADERBOARD_CACHE_SECONDS:
            return hit[1]
    score, tie = _score_columns(game)
    rows = db.execute(
        select(User.id, User.username, User.game_id, score.label("score"), tie.label("tie"),
               func.count(Result.id).label("games"))
        .join(Result, Result.user_id == User.id)
        .where(Result.game == game)
        .group_by(User.id, User.username, User.game_id)
        .order_by(score.desc(), tie.asc(), User.username.asc())
    ).all()
    out, prev, rank = [], None, 0
    for i, r in enumerate(rows, start=1):
        key = (int(r.score or 0), int(r.tie or 0))
        if key != prev:
            rank, prev = i, key
        out.append({"rank": rank, "user_id": r.id, "username": r.username, "game_id": r.game_id,
                    "score": key[0], "games": int(r.games)})
    with _cache_lock:
        _cache[game] = (now, out)
    return out


def _public(entry: dict) -> dict:
    return {k: v for k, v in entry.items() if k != "user_id"}  # username + game ID only


def board(db: Session, game: str, user: User) -> dict:
    rows = standings(db, game)
    top = rows[:config.LEADERBOARD_SIZE]
    mine = next((r for r in rows if r["user_id"] == user.id), None)
    return {
        "game": game,
        "entries": [{**_public(r), "you": r["user_id"] == user.id} for r in top],
        "you": _public(mine) if mine else None,
        "players": len(rows),
    }
