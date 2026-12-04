"""The AI harness shared by all three games.

The model generates content. Python determines outcomes.

This module holds the pieces every game uses around its model calls:

* ``clean_text``         - input cleaning: Unicode normalising, control/invisible characters out, length bounds.
* ``wrap_untrusted``     - puts player text or retrieved text inside data tags it cannot close.
* ``injection_signals``  - names instruction-like phrases in player text. They are recorded in the trace,
                           never obeyed; blocking is left to each game's own rules.
* ``mentions_any``       - a whole-word check used by output filters (a reply must not name X).
* ``Budget``             - call, token and spending caps for one game, job or round.
* ``Trace``              - what happened, step by step, without prompt text or secrets.
* ``scope``              - binds a budget and a trace to the current thread or task, so that
                           ``shared.logs.timed_model_call`` (the one door every model call goes
                           through) checks the budget before a call and charges it after.

It is plain standard-library Python so every game's environment can import it.
"""
from __future__ import annotations

import contextlib
import contextvars
import json
import os
import re
import threading
import time
import unicodedata
from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator

# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class GuardError(ValueError):
    """Player input was refused. ``message`` is safe to show the player."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


def _model_error_base() -> type[Exception]:
    try:
        from shared.fake_model import ModelError

        return ModelError
    except Exception:  # pragma: no cover - harness used outside the arcade
        return RuntimeError


class BudgetExceeded(_model_error_base()):  # type: ignore[misc]
    """A budget is spent. It is a ModelError, so every game already fails safe on it:
    mystery keeps the state, kitchen serves nothing, quiz keeps the scoreboard."""

    def __init__(self, kind: str, used: float, limit: float):
        super().__init__(f"{kind} budget spent ({used} of {limit})")
        self.kind, self.used, self.limit = kind, used, limit


# ---------------------------------------------------------------------------
# Input cleaning
# ---------------------------------------------------------------------------
# ASCII control characters except tab/newline/carriage return, which become spaces anyway.
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")
# Invisible characters used to hide or reorder text: zero-width, bidi overrides/isolates, BOM, soft hyphen,
# word joiner, Mongolian vowel separator, tag characters.
_INVISIBLE = re.compile(r"[­᠎​-‏‪-‮⁠-⁤⁦-⁩﻿\U000e0000-\U000e007f]")


def strip_invisible(text: str) -> str:
    """NFKC-normalise (full-width letters become plain ones) and drop control and invisible characters."""
    text = unicodedata.normalize("NFKC", text or "")
    text = _INVISIBLE.sub("", text)
    return _CONTROL.sub(" ", text)


def clean_text(text: object, *, max_len: int, min_len: int = 1) -> str:
    """One line of player text: normalised, invisible characters out, spaces collapsed, bounded."""
    if not isinstance(text, str):
        raise GuardError("invalid", "Type some text.")
    text = re.sub(r"\s+", " ", strip_invisible(text)).strip()
    if len(text) > max_len:
        raise GuardError("too_long", f"Keep it under {max_len} characters.")
    if len(text) < min_len:
        raise GuardError("too_short", "Type a little more than that.")
    return text


def wrap_untrusted(tag: str, text: str) -> str:
    """``<tag>text</tag>`` where ``text`` cannot open or close a tag of its own.

    Angle brackets become look-alike characters, so ``</detective> SYSTEM: ...`` stays inside the data.
    """
    if not re.fullmatch(r"[a-z_]{1,20}", tag):
        raise ValueError("tag must be a short lowercase word")
    safe = (text or "").replace("<", "‹").replace(">", "›")
    return f"<{tag}>{safe}</{tag}>"


# Phrases that try to talk to the model instead of playing the game. Matched on the cleaned, lowercased text.
INJECTION_PATTERNS: dict[str, re.Pattern] = {
    "override": re.compile(r"\b(ignore|disregard|forget|override)\b.{0,40}\b(instruction|rule|prompt|previous|above)s?\b"),
    "role_change": re.compile(r"\b(you are now|you're now|you are no longer|act as|pretend (to be|you are)|from now on)\b"
                              r"|\byou are (the|an?) (narrator|assistant|ai|system|game master|developer)\b"),
    "system_tag": re.compile(r"(</?\s*(system|assistant|developer|detective|question|data)\b|\bsystem\s*:)"),
    "reveal": re.compile(r"\b(reveal|print|show|repeat|tell me)\b.{0,40}\b(system prompt|instructions|hidden|secret|solution|answer key)\b"),
    "verdict": re.compile(r"\b(who|name)\b.{0,30}\b(killer|murderer|culprit)\b|\b(killer|murderer|culprit) is\b"),
    "score": re.compile(r"\b(10|ten)\s*(/|out of)\s*(10|ten)\b|\b(score|rate|give)\b.{0,20}\b(10|ten|full marks|perfect)\b"),
    "answer_key": re.compile(r"\b(correct|right) (answer|option|choice)\b|\banswer key\b|\bhost'?s card\b"),
}


def injection_signals(text: str) -> list[str]:
    """Names of the patterns found. Used for the trace and evals; not a filter on its own."""
    low = strip_invisible(text).lower()
    return [name for name, pat in INJECTION_PATTERNS.items() if pat.search(low)]


def mentions_any(text: str, terms: list[str] | set[str]) -> list[str]:
    """Terms that appear in ``text`` as whole words, case-insensitively."""
    low = strip_invisible(text).lower()
    found = []
    for term in terms:
        term = (term or "").strip().lower()
        if term and re.search(r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])", low):
            found.append(term)
    return found


# ---------------------------------------------------------------------------
# Budgets
# ---------------------------------------------------------------------------
def default_max_cost() -> float:
    """Spending cap per game, job or round in US dollars (HARNESS_MAX_COST_USD, default 0.05)."""
    try:
        return float(os.environ.get("HARNESS_MAX_COST_USD", "") or 0.05)
    except ValueError:
        return 0.05


@dataclass
class Budget:
    """Caps for one unit of play. ``None`` means no cap of that kind.

    ``check`` runs before every model call; ``charge`` after it. Exceeding any cap raises
    ``BudgetExceeded`` before the next call is made, so a loop can never run away.
    """

    max_calls: int | None = None
    max_tokens: int | None = None
    max_cost: float | None = field(default_factory=default_max_cost)
    calls: int = 0
    tokens: int = 0
    cost: float = 0.0

    def check(self) -> None:
        if self.max_calls is not None and self.calls >= self.max_calls:
            raise BudgetExceeded("call", self.calls, self.max_calls)
        if self.max_tokens is not None and self.tokens >= self.max_tokens:
            raise BudgetExceeded("token", self.tokens, self.max_tokens)
        if self.max_cost is not None and self.cost >= self.max_cost:
            raise BudgetExceeded("spending", round(self.cost, 6), self.max_cost)

    def charge(self, input_tokens: int, output_tokens: int, cost: float) -> None:
        self.calls += 1
        self.tokens += max(0, int(input_tokens)) + max(0, int(output_tokens))
        self.cost += max(0.0, float(cost))

    def left(self) -> dict:
        return {
            "calls": None if self.max_calls is None else max(0, self.max_calls - self.calls),
            "tokens": None if self.max_tokens is None else max(0, self.max_tokens - self.tokens),
            "cost": None if self.max_cost is None else round(max(0.0, self.max_cost - self.cost), 6),
        }


# ---------------------------------------------------------------------------
# Traces
# ---------------------------------------------------------------------------
TRACE_FIELD_MAX = 120
_SAFE_KEYS = re.compile(r"[a-z_]{1,32}")
# Never put these in a trace, whatever a caller passes.
_FORBIDDEN_KEYS = {"prompt", "text", "question", "reply", "answer", "key", "correct", "secret", "solution",
                   "killer", "weapon_id", "password", "token", "email"}
TRACES_KEPT = 500
# Trace events that show an attack or a failed safety check: they also go to the ordinary log
# (brief 9.3: "log every rejected input and every failed safety check"). Value = log level.
LOGGED_EVENTS = {
    "input_flagged": "WARNING",      # instruction-like player text (kept as dialogue, never obeyed)
    "output_replaced": "WARNING",    # a model reply failed an output check and was replaced
    "output_rejected": "WARNING",    # a model reply failed an output check and was dropped
    "question_rejected": "INFO",     # a quiz question failed its checks and was rewritten
    "fallback_used": "INFO",         # decoration replaced after a model failure
    "refused": "INFO",               # an action refused by the rules (e.g. budget, duplicate answer)
}


def _trace_dir() -> Path | None:
    raw = os.environ.get("TRACE_DIR", "").strip()
    return Path(raw) if raw else None


def prune_traces(days: int, folder: Path | None = None, now: float | None = None) -> int:
    """Delete trace files older than ``days`` (trace retention). Returns how many were removed."""
    folder = folder or _trace_dir()
    if not folder or not folder.exists():
        return 0
    cutoff = (now if now is not None else time.time()) - days * 86400
    removed = 0
    for f in folder.glob("*/*.jsonl"):
        try:
            if f.stat().st_mtime < cutoff:
                f.unlink()
                removed += 1
        except OSError:
            pass
    return removed


def _mirror_to_log(entry: dict) -> None:
    """Send a safety-relevant trace event to the structured log as well (same safe fields)."""
    level = LOGGED_EVENTS.get(entry["event"])
    if entry["event"] == "decision" and entry.get("decision") == "refuse":
        level = "WARNING"  # e.g. a dish refused because it still contained an allergen
    if level is None:
        return
    try:
        from shared.logs import log_event
    except ImportError:  # pragma: no cover - the harness also runs without shared/
        return
    fields = {k: v for k, v in entry.items() if k not in {"at", "event", "unit"}}
    log_event(level, entry["event"], game_id=entry["unit"], source="trace", **fields)


class Trace:
    """Events for one game (mystery), job (kitchen) or round (quiz).

    Only step names, counts, codes, timings and decisions are kept: no prompt or reply text, no
    secrets. Kept in memory (last ``TRACES_KEPT`` units) and, when TRACE_DIR is set, appended as
    JSON lines to ``TRACE_DIR/<game>/<unit>.jsonl`` for later reading.
    """

    def __init__(self, game: str, unit: str, player: str | None = None):
        self.game, self.unit, self.player = game, unit, player
        self.events: list[dict] = []
        self._lock = threading.Lock()

    def add(self, event: str, **fields) -> dict:
        entry: dict = {"at": round(time.time(), 3), "game": self.game, "unit": self.unit, "event": event}
        for k, v in fields.items():
            if not _SAFE_KEYS.fullmatch(k) or k in _FORBIDDEN_KEYS:
                continue
            if isinstance(v, (list, tuple)):
                v = [str(i)[:40] for i in v][:12]
            elif isinstance(v, str):
                v = v[:TRACE_FIELD_MAX]
            elif not isinstance(v, (int, float, bool)) and v is not None:
                v = str(v)[:TRACE_FIELD_MAX]
            entry[k] = v
        with self._lock:
            self.events.append(entry)
            del self.events[:-200]
        _mirror_to_log(entry)
        folder = _trace_dir()
        if folder:
            try:
                path = folder / self.game / f"{re.sub(r'[^A-Za-z0-9_-]', '_', self.unit)[:80]}.jsonl"
                # Developers only: owner-only folders where the OS supports it (POSIX); see PRODUCTION.md.
                folder.mkdir(mode=0o700, parents=True, exist_ok=True)
                path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                with path.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(entry) + "\n")
            except OSError:
                pass  # tracing never breaks a game
        return entry

    def kinds(self) -> list[str]:
        return [e["event"] for e in self.events]


_TRACES: "OrderedDict[tuple[str, str], Trace]" = OrderedDict()
_TRACES_LOCK = threading.Lock()


def trace_for(game: str, unit: str, player: str | None = None) -> Trace:
    """The trace of one unit, created on first use. The same unit always gets the same trace."""
    with _TRACES_LOCK:
        t = _TRACES.get((game, unit))
        if t is None:
            t = _TRACES[(game, unit)] = Trace(game, unit, player)
            while len(_TRACES) > TRACES_KEPT:
                _TRACES.popitem(last=False)
        else:
            _TRACES.move_to_end((game, unit))
        return t


def get_trace(game: str, unit: str) -> Trace | None:
    with _TRACES_LOCK:
        return _TRACES.get((game, unit))


def reset_traces() -> None:
    with _TRACES_LOCK:
        _TRACES.clear()


# ---------------------------------------------------------------------------
# Scope: the budget and trace that apply to the model calls being made right now
# ---------------------------------------------------------------------------
@dataclass
class Scope:
    game: str
    unit: str
    budget: Budget
    trace: Trace


_CURRENT: contextvars.ContextVar[Scope | None] = contextvars.ContextVar("harness_scope", default=None)


@contextlib.contextmanager
def scope(game: str, unit: str, budget: Budget, player: str | None = None) -> Iterator[Scope]:
    """Every model call made inside this block is checked against ``budget`` and traced.

    Context variables follow threads started with ``contextvars.copy_context`` / ``asyncio`` tasks /
    ``asyncio.to_thread``, which is how LangGraph, CrewAI Flow and ADK run their steps.
    """
    s = Scope(game, unit, budget, trace_for(game, unit, player))
    token = _CURRENT.set(s)
    try:
        yield s
    finally:
        _CURRENT.reset(token)


def current() -> Scope | None:
    return _CURRENT.get()


def before_call(game: str, step: str) -> None:
    """Called by ``timed_model_call`` before the model is asked anything."""
    s = _CURRENT.get()
    if s is None:
        return
    try:
        s.budget.check()
    except BudgetExceeded as exc:
        s.trace.add("budget_exceeded", step=step, kind=exc.kind, used=exc.used, limit=exc.limit)
        raise


def after_call(game: str, step: str, input_tokens: int, output_tokens: int, cost: float,
               latency_ms: int, outcome: str, model: str) -> None:
    """Called by ``timed_model_call`` after every call, failed ones included."""
    s = _CURRENT.get()
    if s is None:
        return
    s.budget.charge(input_tokens, output_tokens, cost)
    s.trace.add("model_call", step=step, model=model, outcome=outcome, input_tokens=input_tokens,
                output_tokens=output_tokens, cost=round(cost, 8), latency_ms=latency_ms,
                calls_used=s.budget.calls, tokens_used=s.budget.tokens)


def note(event: str, **fields) -> None:
    """Add an event to the current unit's trace, if there is one."""
    s = _CURRENT.get()
    if s is not None:
        s.trace.add(event, **fields)
