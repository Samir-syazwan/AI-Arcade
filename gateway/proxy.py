"""Forward a signed-in player's request to one game service.

* Only paths on the allow-list below are forwarded; anything else is a 404 here.
* The gateway adds ``x-internal-secret``, ``x-player-id`` (the player's public
  game ID, never a token or e-mail) and ``X-Request-ID``. The page's cookies and
  headers are NOT forwarded.
* Every failure comes back in the gateway's one error shape. A game service's
  own 4xx error passes through as a cleaned code + message; 5xx details, stack
  traces and connection errors never reach the page.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass

import httpx

from gateway import config
from gateway.errors import ApiError
from shared.arcade import internal_secret
from shared.logs import log_event

ID = r"[a-f0-9]{32}"


@dataclass(frozen=True)
class Route:
    method: str
    pattern: re.Pattern
    uses_model: bool = False   # counts against the daily model budget
    starts_game: bool = False  # uses the new_game rate limit
    stream: bool = False       # NDJSON passed straight through


def _r(method: str, path: str, **kw) -> Route:
    return Route(method, re.compile(path), **kw)


ROUTES: dict[str, list[Route]] = {
    "mystery": [
        _r("POST", "games", uses_model=True, starts_game=True),
        _r("GET", rf"games/{ID}"),
        _r("POST", rf"games/{ID}/ask", uses_model=True),
        _r("POST", rf"games/{ID}/ask/stream", uses_model=True, stream=True),
        _r("POST", rf"games/{ID}/search", uses_model=True),  # room description (fixed text if the model fails)
        _r("POST", rf"games/{ID}/files", uses_model=True),
        _r("POST", rf"games/{ID}/accuse"),
        _r("POST", rf"games/{ID}/confirm"),  # the verdict is code only
    ],
    "kitchen": [
        _r("POST", "games", starts_game=True),
        _r("GET", rf"games/{ID}"),
        _r("POST", rf"games/{ID}/cook", uses_model=True),
    ],
    "quiz": [
        _r("GET", "topics"),
        _r("POST", "games", uses_model=True, starts_game=True),
        _r("GET", rf"games/{ID}"),
        _r("POST", rf"games/{ID}/next", uses_model=True),
        _r("POST", rf"games/{ID}/answer"),
    ],
}
COMMON = [_r("GET", "health")]
GAME_IN_PATH = re.compile(rf"games/({ID})(?:/|$)")
ERROR_CODE = re.compile(r"[a-z_]{1,40}")

_transport: httpx.AsyncBaseTransport | None = None  # tests swap in httpx.MockTransport


def set_transport(transport: httpx.AsyncBaseTransport | None) -> None:
    global _transport
    _transport = transport


def allowed(game: str, method: str, path: str) -> Route | None:
    if game not in config.GAMES:
        return None
    for route in ROUTES[game] + COMMON:
        if route.method == method and route.pattern.fullmatch(path):
            return route
    return None


def game_id_in(path: str) -> str | None:
    m = GAME_IN_PATH.match(path)
    return m.group(1) if m else None


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=_transport, timeout=config.TIMEOUT_SECONDS)


def _headers(player_game_id: str, request_id: str, has_body: bool) -> dict:
    h = {"x-internal-secret": internal_secret(), "x-player-id": player_game_id,
         "x-request-id": request_id, "accept": "application/json"}
    if has_body:
        h["content-type"] = "application/json"
    return h


def downstream_error(game: str, status: int, body: bytes) -> ApiError:
    """Turn a game service's error into the gateway's shape, without leaking internals."""
    if status == 403:
        # The service refused the gateway itself: the shared secret is wrong. Our fault, not the player's.
        log_event("ERROR", "game_refused_gateway", game=game, status=status)
        return ApiError(502, "bad_gateway", "The game is not available right now.")
    if status >= 500 or status < 400:
        log_event("WARNING", "game_error", game=game, status=status)
        return ApiError(502, "bad_gateway", "The game ran into a problem. Try again.")
    code, message = "error", "That did not work."
    try:
        err = json.loads(body).get("error", {})
        if isinstance(err.get("code"), str) and ERROR_CODE.fullmatch(err["code"]):
            code = err["code"]
        if isinstance(err.get("message"), str) and err["message"].strip():
            message = err["message"].strip()[:300]
    except (ValueError, AttributeError):
        pass
    return ApiError(status, code, message)


def _unavailable(game: str, exc: Exception) -> ApiError:
    if isinstance(exc, httpx.TimeoutException):
        log_event("WARNING", "game_timeout", game=game, error=type(exc).__name__)
        return ApiError(504, "game_timeout", "The game took too long to answer. Try again.")
    log_event("WARNING", "game_unavailable", game=game, error=type(exc).__name__)
    return ApiError(503, "game_unavailable", "That game is not available right now. The other games still work.")


async def forward(game: str, method: str, path: str, body: bytes, player_game_id: str,
                  request_id: str) -> tuple[int, dict]:
    """One JSON request/response. Returns (status, parsed body) or raises ApiError."""
    url = f"{config.service_url(game)}/{path}"
    try:
        async with _client() as client:
            resp = await client.request(method, url, content=body or None,
                                        headers=_headers(player_game_id, request_id, bool(body)))
    except httpx.HTTPError as exc:
        raise _unavailable(game, exc) from exc
    if resp.status_code >= 300:
        raise downstream_error(game, resp.status_code, resp.content)
    try:
        data = resp.json()
    except ValueError as exc:
        log_event("WARNING", "game_bad_reply", game=game, status=resp.status_code)
        raise ApiError(502, "bad_gateway", "The game sent a reply we could not read.") from exc
    if not isinstance(data, dict):
        raise ApiError(502, "bad_gateway", "The game sent a reply we could not read.")
    return resp.status_code, data


async def open_stream(game: str, path: str, body: bytes, player_game_id: str, request_id: str):
    """Start an NDJSON stream. Returns (async iterator of bytes, close coroutine) or raises ApiError."""
    client = _client()
    url = f"{config.service_url(game)}/{path}"
    try:
        req = client.build_request("POST", url, content=body or None,
                                   headers=_headers(player_game_id, request_id, bool(body)))
        resp = await client.send(req, stream=True)
    except httpx.HTTPError as exc:
        await client.aclose()
        raise _unavailable(game, exc) from exc
    if resp.status_code >= 300:
        content = await resp.aread()
        await resp.aclose()
        await client.aclose()
        raise downstream_error(game, resp.status_code, content)

    async def chunks():
        try:
            async for chunk in resp.aiter_bytes():
                yield chunk
        except httpx.HTTPError as exc:
            log_event("WARNING", "game_stream_broken", game=game, error=type(exc).__name__)
            yield (json.dumps({"type": "error", "code": "stream_broken", "message": "The story was cut off. Try again."}) + "\n").encode()
        finally:
            await resp.aclose()
            await client.aclose()

    return chunks()
