"""Fixed output shapes every agent must return. Code validates them with Pydantic.

Keep these in step with ``shared/fake_model.py`` (kitchen answers) and the task prompts.
"""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class Strict(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)


class PantryReport(Strict):
    usable: list[str] = Field(default_factory=list, max_length=12, description="Listed items that are real food")
    rejected: list[str] = Field(default_factory=list, max_length=12, description="Listed items that are not food")


class Recipe(Strict):
    title: str = Field(min_length=2, max_length=80)
    ingredients: list[str] = Field(min_length=1, max_length=16)
    steps: list[str] = Field(min_length=1, max_length=12)


class Nutrition(Strict):
    calories_per_serving: int = Field(ge=0, le=3000)
    tip: str = Field(min_length=1, max_length=200)


class Verdict(Strict):
    score: int = Field(ge=1, le=10)
    comment: str = Field(min_length=1, max_length=300)
    improvement: str = Field(min_length=1, max_length=300)
