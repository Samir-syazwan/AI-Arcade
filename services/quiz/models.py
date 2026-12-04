"""Fixed output shapes for the quiz agents. Code validates every one.

Keep these in step with ``shared/fake_model.py`` (quiz answers) and the agent instructions.
"""
from __future__ import annotations

import json
import re

from pydantic import BaseModel, ConfigDict, Field, field_validator


def parse_json(value) -> dict:
    """Agent output -> dict. Accepts a dict, or text with one JSON object (code fences allowed)."""
    if isinstance(value, dict):
        return value
    match = re.search(r"\{.*\}", str(value or ""), re.S)
    if not match:
        raise ValueError("no JSON object in the agent's reply")
    data = json.loads(match.group(0))
    if not isinstance(data, dict):
        raise ValueError("agent reply is not a JSON object")
    return data


class Strict(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)


class Question(Strict):
    """Written by the question writer. ``correct`` is the answer key: it never leaves the server."""

    question: str = Field(min_length=5, max_length=300)
    options: list[str] = Field(min_length=4, max_length=4)
    correct: int = Field(ge=0, le=3)

    @field_validator("options")
    @classmethod
    def _four_distinct(cls, v: list[str]) -> list[str]:
        v = [o.strip()[:100] for o in v]
        if any(not o for o in v) or len({o.lower() for o in v}) != 4:
            raise ValueError("options must be four distinct, non-empty answers")
        return v


class Answer(Strict):
    """A contestant's pick: must be one of the four options."""

    choice: int = Field(ge=0, le=3)
    reason: str = Field(default="", max_length=200)


class HostLine(Strict):
    line: str = Field(min_length=1, max_length=200)


class FactCheck(Strict):
    """The fact checker answers the question itself; code compares its pick with the key."""

    choice: int = Field(ge=0, le=3)
    ok: bool = True
    note: str = Field(default="", max_length=200)


class PublicQuestion(Strict):
    """What the panel and the page see: no key."""

    question: str
    options: list[str]

    @classmethod
    def from_question(cls, q: Question) -> "PublicQuestion":
        return cls(question=q.question, options=list(q.options))

    def as_text(self) -> str:
        return self.question + "\n" + "\n".join(f"{i}. {o}" for i, o in enumerate(self.options))
