r"""The cooking show as a CrewAI Flow.

    inspect_pantry -> pantry_gate --cook_now--> cook -> check_and_judge --serve--> serve_dish
                                  \--empty_pantry--------------------------\--refuse--> refuse_dish
                                                  ^------- redo (max twice) --/

Code decides every branch: the allergy check runs first and is plain Python
(rules.unsafe), the pass score and the redo cap live in rules.decide.
A dish that fails the allergy check is refused even if every agent missed it.
"""
from __future__ import annotations

from typing import Callable

from pydantic import BaseModel, Field

from harness import guard
from kitchen import crew, rules  # crew imports llm first, which disables telemetry
from crewai.flow.flow import Flow, listen, or_, router, start  # noqa: E402

PROGRESS: dict[str, Callable[[str, dict], None]] = {}  # job_id -> callback set by jobs.py


class CookingState(BaseModel):
    job_id: str = ""
    owner: str = ""
    request_id: str | None = None
    ingredients: list[str] = Field(default_factory=list)
    allergies: list[str] = Field(default_factory=list)
    usable: list[str] = Field(default_factory=list)
    rejected: list[str] = Field(default_factory=list)
    set_aside: list[dict] = Field(default_factory=list)
    attempt: int = 0
    feedback: str | None = None
    attempts: list[dict] = Field(default_factory=list)
    recipe: dict | None = None
    nutrition: dict | None = None
    verdict: dict | None = None
    outcome: str = ""   # served | refused
    reason: str = ""


class CookingFlow(Flow[CookingState]):
    suppress_flow_events: bool = True  # no console panels; our JSON logs are the record

    def _ctx(self) -> dict:
        return {"request_id": self.state.request_id, "player_id": self.state.owner}

    def _progress(self, stage: str, **extra) -> None:
        hook = PROGRESS.get(self.state.job_id)
        if hook:
            hook(stage, {**extra, "attempt": self.state.attempt})

    # 1. Inspect: the inspector may only remove items; code keeps what the player actually listed.
    @start()
    def inspect_pantry(self) -> None:
        self._progress("inspecting")
        report = crew.inspect_pantry(self.state.ingredients, self._ctx())
        listed = set(self.state.ingredients)
        model_rejected = {r.lower().strip() for r in report.rejected} & listed
        kept = [i for i in self.state.ingredients if i not in model_rejected]
        set_aside = [{"item": i, "allergy": hits[0]} for i in kept if (hits := rules.unsafe(i, self.state.allergies))]
        aside = {s["item"] for s in set_aside}
        self.state.rejected = [i for i in self.state.ingredients if i in model_rejected]
        self.state.set_aside = set_aside
        self.state.usable = [i for i in kept if i not in aside]
        guard.note("pantry_checked", usable=len(self.state.usable), rejected=len(self.state.rejected),
                   set_aside=len(set_aside))

    @router(inspect_pantry)
    def pantry_gate(self) -> str:
        if self.state.usable:
            return "cook_now"
        self.state.reason = "The pantry inspector found nothing safe to cook with."
        return "empty_pantry"

    # 2. Cook: chef writes the recipe, nutritionist reviews it.
    @listen(or_("cook_now", "redo"))
    def cook(self) -> None:
        self.state.attempt += 1
        self._progress("cooking")
        recipe, nutrition = crew.cook(self.state.usable, self.state.allergies, self.state.feedback, self._ctx())
        self.state.recipe, self.state.nutrition, self.state.verdict = recipe.model_dump(), nutrition.model_dump(), None

    # 3. Check (code) then judge (critic sees only the recipe).
    @router(cook)
    def check_and_judge(self) -> str:
        recipe = crew.Recipe.model_validate(self.state.recipe)
        served_text = crew.recipe_card(recipe) + "\n" + self.state.nutrition["tip"]
        hits = rules.unsafe(served_text, self.state.allergies)
        entry = {"attempt": self.state.attempt, "recipe": self.state.recipe, "nutrition": self.state.nutrition,
                 "allergy_hits": hits, "verdict": None}
        if hits:
            guard.note("decision", attempt=self.state.attempt, decision="refuse", allergy_hits=hits)
            entry["decision"] = "refuse"
            self.state.attempts.append(entry)
            self.state.reason = f"Refused for safety: the recipe contains {', '.join(hits)}, which the diner is allergic to."
            return "refuse"
        self._progress("judging")
        verdict = crew.judge(recipe, self._ctx())
        self.state.verdict = verdict.model_dump()
        decision = rules.decide([], verdict.score, self.state.attempt)
        entry.update(verdict=self.state.verdict, decision=decision)
        guard.note("decision", attempt=self.state.attempt, decision=decision, score=verdict.score,
                   pass_score=rules.PASS_SCORE, max_attempts=rules.MAX_ATTEMPTS)
        self.state.attempts.append(entry)
        if decision == "redo":
            self.state.feedback = verdict.improvement
        elif decision == "refuse":
            self.state.reason = (f"The critic scored {verdict.score}/10, below the pass mark of {rules.PASS_SCORE}, "
                                 f"after {self.state.attempt} attempts.")
        return decision

    # 4. Serve or refuse.
    @listen("serve")
    def serve_dish(self) -> None:
        self.state.outcome = "served"
        self._progress("served")

    @listen(or_("refuse", "empty_pantry"))
    def refuse_dish(self) -> None:
        self.state.outcome = "refused"
        self._progress("refused")
