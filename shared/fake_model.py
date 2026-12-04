"""The practice model: fixed, repeatable answers with no network call.

Kitchen and quiz answers are JSON in exactly the shapes their Pydantic models
expect (kitchen/models.py, quiz/models.py). Keep them in step when those change.

FAKE_MODE (env, or ``set_fake_mode`` in tests) simulates failures:
  ok       normal answers
  invalid  text that does not match any output shape
  timeout  raises ModelTimeout
  error    raises ModelError
"""
from __future__ import annotations

import json
import os

from shared.recorder import ModelResult

FAKE_MODEL_NAME = "fake-model"
MODES = {"ok", "invalid", "timeout", "error"}


class ModelError(RuntimeError):
    """The model call failed."""


class ModelTimeout(ModelError, TimeoutError):
    """The model did not answer in time."""


# One fixed answer per game and step. The first entry of each game is its default.
ANSWERS: dict[str, dict[str, object]] = {
    "mystery": {
        "suspect": "I was in the library all evening, reading by the fire. Ask the butler if you doubt me.",
        "atmosphere": "Dust hangs in the lamplight. Something here has been moved recently.",
        "files": "According to the police notes, the study clock stopped at 11:40. (source: police_notes.md)",
    },
    "kitchen": {
        "pantry": {"usable": [], "rejected": []},  # code keeps every cleaned item the inspector did not reject
        # {pantry} / {first} / {pantry_text} are filled with the accepted ingredients (kitchen/llm.py).
        "recipe": {
            "title": "{first} Leftover Skillet",
            "ingredients": ["{pantry}", "olive oil", "salt"],
            "steps": [
                "Wash and chop the {pantry_text}.",
                "Warm the olive oil in a wide pan over medium heat.",
                "Cook everything for 8 to 10 minutes, stirring often.",
                "Season with salt, taste, and serve hot.",
            ],
        },
        "nutrition": {"calories_per_serving": 450, "tip": "Add a squeeze of lime for freshness."},
        "verdict": {"score": 8, "comment": "Simple, balanced and well seasoned.", "improvement": "Add some crunch."},
    },
    "quiz": {
        "question": {
            "question": "Which planet is known as the Red Planet?",
            "options": ["Venus", "Mars", "Jupiter", "Mercury"],
            "correct": 1,
        },
        "answer": {"choice": 1, "reason": "Iron oxide on its surface makes it look red."},
        "host": {"line": "Welcome back, contestants! Fingers on buzzers!"},
        "fact": {"choice": 1, "ok": True, "note": "The question has one clearly correct answer."},
    },
}

_mode_override: str | None = None


def set_fake_mode(mode: str | None) -> None:
    """Tests switch failure simulation on and off with this."""
    global _mode_override
    if mode is not None and mode not in MODES:
        raise ValueError(f"FAKE_MODE must be one of {sorted(MODES)}")
    _mode_override = mode


def fake_mode() -> str:
    mode = _mode_override or os.environ.get("FAKE_MODE", "").strip().lower() or "ok"
    return mode if mode in MODES else "ok"


def fake_reply(game: str, step: str | None = None) -> str:
    """Return the fixed answer for a game (and optional step) as text."""
    if game not in ANSWERS:
        raise ValueError(f"Unknown game {game!r}")
    mode = fake_mode()
    if mode == "timeout":
        raise ModelTimeout(f"practice model timed out ({game})")
    if mode == "error":
        raise ModelError(f"practice model failed ({game})")
    if mode == "invalid":
        return "Sorry, I cannot answer in that format."
    answers = ANSWERS[game]
    answer = answers[step] if step in answers else next(iter(answers.values()))
    return answer if isinstance(answer, str) else json.dumps(answer)


def fake_call(game: str, step: str | None = None, prompt: str = "") -> ModelResult:
    """Like a real call: text plus repeatable token counts (about 4 chars per token)."""
    text = fake_reply(game, step)
    return ModelResult(
        text=text,
        input_tokens=max(1, len(prompt) // 4),
        output_tokens=max(1, len(text) // 4),
        model=FAKE_MODEL_NAME,
    )
