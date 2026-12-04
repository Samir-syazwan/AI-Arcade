"""Structured logs: one JSON object per line, one request ID per player click.

Every line has time, service, level, event and request_id. Game lines add game, game_id, step,
player_id (the public Game ID, never an email), and for model calls model, input_tokens,
output_tokens, latency_ms, cost and outcome.

Never logged: passwords, password hashes, tokens, keys, secrets, cookies, secret game answers,
full prompts. Field names containing a NEVER_LOG word are redacted. Full prompts and replies are
not written anywhere by default; traces (harness/guard.py) keep only steps, counts and decisions.

Retention: with LOG_DIR set, files rotate at midnight and LOG_RETENTION_DAYS (default 7) old
files are kept; with TRACE_DIR set, trace files older than TRACE_RETENTION_DAYS (default 7) are
deleted at every service start (and by ``python scripts/monitor.py prune``).
"""
from __future__ import annotations

import contextvars
import json
import logging
import logging.handlers
import os
import re
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Awaitable, Callable

from shared import recorder
from shared.recorder import ModelResult

SERVICE_NAME = os.environ.get("SERVICE_NAME", "arcade")
NEVER_LOG = {
    "password", "token", "api_key", "apikey", "secret", "authorization", "cookie",
    "hash", "prompt", "answer_key", "solution", "killer",
}
MAX_FIELD_LENGTH = 300
REDACTED = "[redacted]"

REQUEST_ID: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="-")

_logger = logging.getLogger("arcade.events")
_logger.propagate = False
_configured = False


def configure(service: str) -> None:
    """Call once at service start-up."""
    global SERVICE_NAME, _configured
    SERVICE_NAME = service
    if _configured:
        return
    _logger.setLevel(os.environ.get("LOG_LEVEL", "INFO").upper())
    stream = logging.StreamHandler(sys.stdout)
    stream.setFormatter(logging.Formatter("%(message)s"))
    _logger.addHandler(stream)
    log_dir = os.environ.get("LOG_DIR", "").strip()
    if log_dir:
        Path(log_dir).mkdir(parents=True, exist_ok=True)
        # Rotate daily, keep LOG_RETENTION_DAYS days, delete older files automatically.
        fh = logging.handlers.TimedRotatingFileHandler(
            Path(log_dir) / f"{service}.log", when="midnight", backupCount=retention_days("LOG_RETENTION_DAYS"),
            encoding="utf-8",
        )
        fh.setFormatter(logging.Formatter("%(message)s"))
        _logger.addHandler(fh)
    _configured = True
    try:
        from harness import guard

        removed = guard.prune_traces(retention_days("TRACE_RETENTION_DAYS"))
        if removed:
            log_event("INFO", "traces_pruned", files=removed)
    except ImportError:  # pragma: no cover - the gateway environment may not ship the harness
        pass


def retention_days(name: str, default: int = 7) -> int:
    try:
        return max(1, int(os.environ.get(name, "") or default))
    except ValueError:
        return default


def new_request_id() -> str:
    return "req_" + uuid.uuid4().hex[:16]


_ALWAYS_SUBSTRING = {"password", "secret", "authorization", "cookie", "api_key", "apikey", "answer_key"}


def _is_secret_name(name: str) -> bool:
    """``access_token`` and ``password_hash`` are secret; ``input_tokens`` is not."""
    low = name.lower()
    if any(word in low for word in _ALWAYS_SUBSTRING):
        return True
    return any(part in NEVER_LOG for part in re.split(r"[^a-z0-9]+", low))


def clean_fields(fields: dict) -> dict:
    """Hide secret-named fields and cut long values."""
    cleaned: dict = {}
    for key, value in fields.items():
        if _is_secret_name(key):
            cleaned[key] = REDACTED
            continue
        if isinstance(value, dict):
            cleaned[key] = clean_fields(value)
        elif isinstance(value, (int, float, bool)) or value is None:
            cleaned[key] = value
        else:
            text = str(value)
            cleaned[key] = text if len(text) <= MAX_FIELD_LENGTH else text[:MAX_FIELD_LENGTH] + "…"
    return cleaned


def log_event(level: str, event: str, request_id: str | None = None, **fields) -> dict:
    """Write one JSON line and return it (handy in tests)."""
    if "player" in fields and "player_id" not in fields:
        fields["player_id"] = fields.pop("player")  # one name for the public player ID in every service
    entry = {
        "time": datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"),
        "service": SERVICE_NAME,
        "level": level.upper(),
        "event": event,
        "request_id": request_id or REQUEST_ID.get(),
        **clean_fields(fields),
    }
    _logger.log(getattr(logging, level.upper(), logging.INFO), json.dumps(entry, default=str))
    return entry


def call_cost(input_tokens: int, output_tokens: int, model: str = "") -> float:
    if model == "fake-model":  # the practice model is free
        return 0.0
    try:
        pin = float(os.environ.get("PRICE_INPUT_PER_M", "0") or 0)
        pout = float(os.environ.get("PRICE_OUTPUT_PER_M", "0") or 0)
    except ValueError:
        return 0.0
    return (input_tokens * pin + output_tokens * pout) / 1_000_000


def _configured_model() -> str:
    """The model a failed call was meant for (no result to read it from)."""
    try:
        from shared.arcade import llm_settings

        return llm_settings()["LLM_MODEL"]
    except Exception:
        return "unknown"


def timed_model_call(
    game: str,
    step: str,
    request_id: str | None,
    call: Callable[[], ModelResult],
    player_id: str | None = None,
) -> ModelResult:
    """Check the harness budget, time a model call, log it, and write it to the recorder."""
    _check_budget(game, step, request_id, player_id)
    started, t0 = time.time(), time.perf_counter()
    result, outcome, error_text = None, "ok", None
    try:
        result = call()
        return result
    except TimeoutError as exc:
        outcome, error_text = "timeout", str(exc)
        raise
    except Exception as exc:
        outcome, error_text = "error", type(exc).__name__
        raise
    finally:
        _finish_call(game, step, request_id, player_id, started, t0, result, outcome, error_text)


async def timed_model_call_async(
    game: str,
    step: str,
    request_id: str | None,
    call: Callable[[], Awaitable[ModelResult]],
    player_id: str | None = None,
) -> ModelResult:
    """``timed_model_call`` for async model clients (Google ADK)."""
    _check_budget(game, step, request_id, player_id)
    started, t0 = time.time(), time.perf_counter()
    result, outcome, error_text = None, "ok", None
    try:
        result = await call()
        return result
    except TimeoutError as exc:
        outcome, error_text = "timeout", str(exc)
        raise
    except Exception as exc:
        outcome, error_text = "error", type(exc).__name__
        raise
    finally:
        _finish_call(game, step, request_id, player_id, started, t0, result, outcome, error_text)


def _check_budget(game: str, step: str, request_id: str | None, player_id: str | None) -> None:
    """The harness budget of the current game/job/round (harness/guard.py). Raises before any call is made."""
    from harness import guard

    try:
        guard.before_call(game, step)
    except guard.BudgetExceeded as exc:
        log_event("WARNING", "budget_exceeded", request_id, game=game, step=step, kind=exc.kind,
                  used=exc.used, limit=exc.limit, player=player_id)
        raise


def _finish_call(game, step, request_id, player_id, started, t0, result, outcome, error_text) -> None:
    duration = time.perf_counter() - t0
    tin = result.input_tokens if result else 0
    tout = result.output_tokens if result else 0
    model = result.model if result else _configured_model()
    retries = result.retries if result else 0
    recorder.record(game, step, started, duration, tin, tout, model, outcome, retries,
                    player_id=player_id, request_id=request_id or REQUEST_ID.get(), error_text=error_text)
    from harness import guard

    scope = guard.current()
    log_event("INFO" if outcome == "ok" else "WARNING", "model_call", request_id,
              game=game, game_id=scope.unit if scope else None, step=step, model=model, input_tokens=tin,
              output_tokens=tout, latency_ms=round(duration * 1000), cost=round(call_cost(tin, tout, model), 8),
              outcome=outcome, retries=retries, player_id=player_id)

    guard.after_call(game, step, tin, tout, call_cost(tin, tout, model), round(duration * 1000), outcome, model)
