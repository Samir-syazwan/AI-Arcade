"""Records every model call in one standard shape.

Stage 9 (report.py) and Stage 11 (logs) both read from here, so the cost
report and the logs always agree.
"""
from __future__ import annotations

import json
import os
import threading
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path


@dataclass
class ModelResult:
    """What one model call returned, with the provider's own token counts."""

    text: str
    input_tokens: int
    output_tokens: int
    model: str
    retries: int = 0


@dataclass
class CallRecord:
    game: str
    step: str
    started_at: str
    ended_at: str
    duration_s: float
    input_tokens: int
    output_tokens: int
    model: str
    outcome: str  # ok | error | timeout | invalid | retry
    retries: int = 0
    run: int | None = None
    player_id: str | None = None
    request_id: str | None = None
    error_text: str | None = None
    extra: dict = field(default_factory=dict)


CALLS: list[CallRecord] = []
_LOCK = threading.Lock()
_current_run: int | None = None


def set_run(run: int | None) -> None:
    """report.py sets the run number so every call is tagged with it."""
    global _current_run
    _current_run = run


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()


def record(
    game: str,
    step: str,
    started: float,
    duration_s: float,
    input_tokens: int,
    output_tokens: int,
    model: str,
    outcome: str,
    retries: int = 0,
    player_id: str | None = None,
    request_id: str | None = None,
    error_text: str | None = None,
) -> CallRecord:
    """Store one model call. ``started`` is a ``time.time()`` value."""
    rec = CallRecord(
        game=game,
        step=step,
        started_at=_iso(started),
        ended_at=_iso(started + duration_s),
        duration_s=round(duration_s, 6),
        input_tokens=int(input_tokens),
        output_tokens=int(output_tokens),
        model=model,
        outcome=outcome,
        retries=int(retries),
        run=_current_run,
        player_id=player_id,
        request_id=request_id,
        error_text=(error_text or None) and error_text[:300],
    )
    with _LOCK:
        CALLS.append(rec)
        path = os.environ.get("RECORDER_FILE", "").strip()
        if path:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            with open(path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(asdict(rec)) + "\n")
    return rec


def reset() -> None:
    with _LOCK:
        CALLS.clear()


def snapshot() -> list[dict]:
    with _LOCK:
        return [asdict(c) for c in CALLS]
