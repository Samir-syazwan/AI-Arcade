"""Midnight Mansion dials. Change values and test the effect; keep the names."""
from __future__ import annotations

from pathlib import Path

from shared.arcade import number, setting

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"

MAX_QUESTIONS = 12
MAX_QUESTION_LENGTH = 200
MIN_QUESTION_LENGTH = 2
MAX_TOKENS_PER_GAME = int(number("MYSTERY_MAX_TOKENS_PER_GAME", 20000))
MAX_COST_PER_GAME = float(number("MYSTERY_MAX_COST_PER_GAME", 0.05))   # US dollars; the practice model costs 0
MAX_MODEL_CALLS_PER_ACTION = 2   # one action makes at most one call today; the harness stops a loop at two
RECENT_ANSWERS_IN_PROMPT = 3
SEARCH_RESULTS = 2
HISTORY_IN_VIEW = 40

MODEL_TIMEOUT_SECONDS = number("LLM_TIMEOUT_SECONDS", 30)
MODEL_MAX_RETRIES = int(number("LLM_MAX_RETRIES", 1))

FALLBACK_ATMOSPHERE = "You search the room carefully, lamp in hand."


def checkpoint_path() -> str:
    return setting("MYSTERY_DB", str(HERE / "runtime" / "checkpoints.db"))
