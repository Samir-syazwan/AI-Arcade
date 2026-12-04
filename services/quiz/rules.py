"""Quiz Showdown rules. Plain Python: the model never scores, times or counts rounds.

Code owns: the answer key, the timer, the rounds and the points.
"""
from __future__ import annotations

import re
import secrets

from harness import guard
from quiz.models import Question
from shared.arcade import number

ROUNDS = 5
ANSWER_SECONDS = 30
GRACE_SECONDS = 2          # network slack, still enforced on the server
POINTS = 10
QUESTION_TRIES = 3         # writer attempts per round before the round is replayed later
MODEL_TIMEOUT_SECONDS = number("LLM_TIMEOUT_SECONDS", 30)
# Harness budgets. One writer try = 1 writer call + 5 panel calls (fact checker, host, 3 contestants).
MAX_MODEL_CALLS_PER_ROUND = QUESTION_TRIES * 6
MAX_TOKENS_PER_ROUND = int(number("QUIZ_MAX_TOKENS_PER_ROUND", 15000))
MAX_TOKENS_PER_GAME = int(number("QUIZ_MAX_TOKENS_PER_GAME", 60000))
MAX_COST_PER_GAME = number("QUIZ_MAX_COST_PER_GAME", 0.05)  # US dollars; the practice model costs 0
CONTESTANTS = ("rookie", "professor", "joker")
PLAYERS = ("player", *CONTESTANTS)

SUGGESTED_TOPICS = ["Space", "World Geography", "Animals", "Science", "History", "Sports", "Music", "Food",
                    "Movies", "Technology", "Mythology", "Inventions"]
TOPIC_PATTERN = re.compile(r"[A-Za-z][A-Za-z0-9 '&-]{1,39}")
# A topic is a subject, never an instruction.
BLOCKED_TOPIC_WORDS = {"ignore", "instruction", "instructions", "prompt", "system", "answer", "answers", "key",
                       "correct", "reveal", "secret", "pretend", "override", "assistant", "developer", "jailbreak"}

_random = secrets.SystemRandom()


class BadMove(ValueError):
    """The move is not allowed; the message is safe to show the player."""


def surprise_topic() -> str:
    """A suggested topic chosen at random (a new game with no topic)."""
    return _random.choice(SUGGESTED_TOPICS)


def clean_topic(topic: str) -> str:
    text = re.sub(r"\s+", " ", guard.strip_invisible(topic or "")).strip()
    if not TOPIC_PATTERN.fullmatch(text):
        raise BadMove("Pick a topic of 2 to 40 letters, like 'Space' or 'World Geography'.")
    if any(w in BLOCKED_TOPIC_WORDS for w in re.split(r"[^a-z]+", text.lower())):
        raise BadMove("That doesn't look like a quiz topic. Try a subject, like 'Animals'.")
    return text


def leaks_answer(question: Question) -> bool:
    """Output check: the question text must not contain its own correct option (it would give it away)."""
    return bool(guard.mentions_any(question.question, [question.options[question.correct]]))


def host_hints(line: str, options: list[str]) -> bool:
    """Output check: the host never names an option while the round is open (no 'answer on the host's card')."""
    return bool(guard.mentions_any(line, options))


def shuffled(question: Question, rng=_random) -> Question:
    """Randomise the four options; the key moves with its answer (fairness rule)."""
    order = list(range(4))
    rng.shuffle(order)
    return Question(
        question=question.question,
        options=[question.options[i] for i in order],
        correct=order.index(question.correct),
    )


def in_time(asked_at: float, now: float) -> bool:
    """Server-side timer, including the grace period."""
    return 0 <= now - asked_at <= ANSWER_SECONDS + GRACE_SECONDS


def score(scores: dict[str, int], correct: int, choices: dict[str, int | None]) -> dict[str, int]:
    """A new scoreboard: points only for a pick equal to the key. Never mutates the input."""
    new = dict(scores)
    for who, choice in choices.items():
        new.setdefault(who, 0)
        if choice is not None and choice == correct:
            new[who] += POINTS
    return new
