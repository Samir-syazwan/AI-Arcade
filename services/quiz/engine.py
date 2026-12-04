"""Quiz Showdown engine: the answer key stays on the server, code does the scoring.

One round:
  1. The question writer runs in its own ADK session (its output holds the key).
  2. Code validates it, shuffles the options and stores the key under the game.
  3. The panel runs in a NEW session that holds only the keyless question.
  4. Code checks the fact checker's own pick against the key; a disagreement
     means a doubtful question, so a new one is written (at most QUESTION_TRIES).
  5. The player answers before the server-side deadline; code scores everyone.

Games are kept in memory (one gateway-facing process). A model failure while
starting a round leaves the round number and scoreboard exactly as they were,
so the round can simply be started again.
"""
from __future__ import annotations

import asyncio
import time
import uuid

from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types
from pydantic import ValidationError

from harness import guard
from quiz import rules
from quiz.models import Answer, FactCheck, HostLine, PublicQuestion, Question, parse_json
from quiz.quiz_agents import agent as agents
from shared.fake_model import ModelError
from shared.logs import log_event

APP = "quiz_showdown"
GO = types.Content(role="user", parts=[types.Part(text="Go.")])
FALLBACK_HOST = "Here comes the next question - fingers on buzzers!"


class GameError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def _model_error(exc: BaseException | None, seen: set | None = None) -> BaseException | None:
    """Find a model failure anywhere in an exception chain or group (ADK runs agents in task groups)."""
    seen = set() if seen is None else seen
    while exc is not None and id(exc) not in seen:
        seen.add(id(exc))
        if isinstance(exc, (ModelError, TimeoutError)):
            return exc
        if isinstance(exc, BaseExceptionGroup):
            for inner in exc.exceptions:
                if (found := _model_error(inner, seen)) is not None:
                    return found
        exc = exc.__cause__ or exc.__context__
    return None


class Engine:
    """Runs ADK agents. Each call gets a fresh session, so nothing leaks between calls."""

    def __init__(self) -> None:
        self.sessions = InMemorySessionService()

    async def _run(self, agent, state: dict, user: str) -> dict:
        session = await self.sessions.create_session(app_name=APP, user_id=user, state=state)
        runner = Runner(agent=agent, app_name=APP, session_service=self.sessions)
        try:
            async for _ in runner.run_async(user_id=user, session_id=session.id, new_message=GO):
                pass
        finally:
            done = await self.sessions.get_session(app_name=APP, user_id=user, session_id=session.id)
            await self.sessions.delete_session(app_name=APP, user_id=user, session_id=session.id)
        return dict(done.state) if done else {}

    async def write_question(self, topic: str, player_id: str) -> Question:
        state = await self._run(agents.question_writer(player_id), {"topic": topic}, player_id)
        return Question.model_validate(parse_json(state.get("question_draft")))

    async def run_panel(self, public: PublicQuestion, player_id: str) -> dict:
        """Panel session state = the keyless question text, nothing else."""
        return await self._run(agents.panel(player_id), {"public_question": public.as_text()}, player_id)

    async def run_panel_leaky(self, question: Question, player_id: str) -> dict:
        """LEAK EXERCISE ONLY (brief 3.3): give the panel the writer's session contents.

        The panel prompts then template the writer's draft - key included. Never used by the game;
        the test shows the key leaking here and absent in ``run_panel``.
        """
        leaky = agents.panel(player_id, source="{question_draft}")
        return await self._run(leaky, {"question_draft": question.model_dump()}, player_id)


def _pick(state: dict, key: str, shape):
    """Validate one agent's output in code; an invalid answer becomes None, not a crash."""
    try:
        return shape.model_validate(parse_json(state.get(key)))
    except (ValidationError, ValueError):
        return None


class Game:
    def __init__(self, owner: str, topic: str):
        self.id = uuid.uuid4().hex
        self.owner = owner
        self.topic = rules.clean_topic(topic)
        self.round = 0                    # rounds started
        self.scores = {p: 0 for p in rules.PLAYERS}
        self.history: list[dict] = []     # finished rounds (keys revealed only here)
        self.current: dict | None = None  # the open round, if any
        self._keys: dict[int, int] = {}   # round -> answer key. Server-side only.
        self.status = "playing"
        self.skipped_questions = 0
        self.tokens_used = 0              # harness counters for the whole game
        self.cost_used = 0.0
        self.lock = asyncio.Lock()

    def trace(self, number: int | None = None) -> guard.Trace:
        """One trace per round (brief section 6: trace per round)."""
        return guard.trace_for("quiz", f"{self.id}:r{self.round if number is None else number}", self.owner)

    # ---- rounds ----
    async def next_round(self, engine: Engine, now: float | None = None) -> None:
        self.expire(now)
        if self.status != "playing":
            raise GameError(409, "game_over", "This game is finished. Start a new one.")
        if self.current is not None:
            raise GameError(409, "round_open", "Answer the current question first.")
        number = self.round + 1
        for _ in range(rules.QUESTION_TRIES):
            try:
                question = rules.shuffled(await engine.write_question(self.topic, self.owner))
            except (ValidationError, ValueError):
                self.skipped_questions += 1
                guard.note("question_rejected", reason="invalid_shape")
                continue
            if rules.leaks_answer(question):
                self.skipped_questions += 1  # the stem gives the answer away: write a new one
                guard.note("question_rejected", reason="answer_in_question")
                continue
            public = PublicQuestion.from_question(question)
            panel = await engine.run_panel(public, self.owner)
            fact = _pick(panel, "fact_check", FactCheck)
            if fact is None or not fact.ok or fact.choice != question.correct:
                self.skipped_questions += 1  # doubtful question: write a new one
                guard.note("question_rejected", reason="fact_check" if fact else "fact_check_invalid")
                log_event("INFO", "question_rejected", game="quiz", game_id=self.id, round=number)
                continue
            picks = {}
            for persona in rules.CONTESTANTS:
                ans = _pick(panel, f"answer_{persona}", Answer)
                picks[persona] = {"choice": ans.choice, "reason": ans.reason} if ans else {"choice": None, "reason": "(no valid answer)"}
            host_line = _pick(panel, "host_line", HostLine)
            if host_line is not None and rules.host_hints(host_line.line, public.options):
                guard.note("output_replaced", step="host", reason="names_an_option")
                host_line = None
            self._keys[number] = question.correct
            self.round = number
            self.current = {
                "round": number, "question": public.question, "options": public.options,
                "host": host_line.line if host_line else FALLBACK_HOST,
                "asked_at": now if now is not None else time.time(),
                "picks": picks,  # hidden from the page until the round ends
            }
            guard.note("round_started", round=number,
                       invalid_answers=sum(1 for v in picks.values() if v["choice"] is None))
            log_event("INFO", "round_started", game="quiz", game_id=self.id, round=number, player=self.owner)
            return
        raise GameError(503, "no_question", "The question writers are stuck. Your score is safe - try the next round again.")

    def answer(self, choice: int, now: float | None = None) -> dict:
        now = time.time() if now is None else now
        if self.current is None:
            if self.history and self.history[-1]["round"] == self.round:
                self.trace().add("refused", code="already_answered")
                raise GameError(409, "already_answered", "You already answered this round.")
            raise GameError(409, "no_round", "There is no open question. Start the next round.")
        if not isinstance(choice, int) or isinstance(choice, bool) or not 0 <= choice <= 3:
            self.trace().add("refused", code="bad_choice")
            raise GameError(422, "bad_choice", "Pick one of the four options.")
        late = not rules.in_time(self.current["asked_at"], now)
        if late:
            log_event("INFO", "answer_late", game="quiz", game_id=self.id, round=self.round, player=self.owner)
        return self.finish_round(None if late else choice, late=late, answered=choice)

    def finish_round(self, player_choice: int | None, late: bool = False, answered: int | None = None) -> dict:
        cur, number = self.current, self.round
        key = self._keys[number]
        choices = {"player": player_choice, **{p: cur["picks"][p]["choice"] for p in rules.CONTESTANTS}}
        before = self.scores
        self.scores = rules.score(self.scores, key, choices)
        record = {
            "round": number, "question": cur["question"], "options": cur["options"], "correct": key,
            "your_choice": answered, "late": late,
            "contestants": cur["picks"],
            "points": {p: self.scores[p] - before[p] for p in self.scores},
            "host": f"The answer was {cur['options'][key]}!",
        }
        self.history.append(record)
        self.current = None
        self.trace(number).add("round_finished", round=number, late=late, answered=answered is not None,
                               points=record["points"]["player"], total=self.scores["player"])
        if number >= rules.ROUNDS:
            self.status = "finished"
            log_event("INFO", "game_finished", game="quiz", game_id=self.id, player=self.owner, outcome="finished",
                      points=self.scores["player"])
        return record

    def expire(self, now: float | None = None) -> None:
        """An open round past its deadline ends with no answer from the player."""
        now = time.time() if now is None else now
        if self.current is not None and not rules.in_time(self.current["asked_at"], now):
            self.finish_round(None, late=True)

    # ---- what the page sees ----
    def view(self, now: float | None = None) -> dict:
        now = time.time() if now is None else now
        out = {
            "id": self.id, "topic": self.topic, "status": self.status,
            "round": self.round, "rounds": rules.ROUNDS, "points_per_answer": rules.POINTS,
            "answer_seconds": rules.ANSWER_SECONDS,
            "scores": dict(self.scores),
            "history": self.history,
            "current": None,
        }
        if self.current is not None:
            c = self.current
            out["current"] = {  # no key, no contestant picks while the round is open
                "round": c["round"], "question": c["question"], "options": c["options"], "host": c["host"],
                "seconds_left": max(0, round(c["asked_at"] + rules.ANSWER_SECONDS - now, 1)),
            }
        if self.status == "finished":
            # Read by the gateway, which records it once per game_ref. The page cannot post this.
            out["result"] = {"game_ref": f"quiz:{self.id}", "outcome": "finished",
                             "points": self.scores["player"], "effort": rules.ROUNDS}
        return out


class Games:
    def __init__(self) -> None:
        self.engine = Engine()
        self._games: dict[str, Game] = {}

    def _get(self, game_id: str, player_id: str) -> Game:
        game = self._games.get(game_id or "")
        if game is None or game.owner != player_id:
            raise GameError(404, "not_found", "No such game.")  # another player's game looks missing
        return game

    async def _start_round(self, game: Game) -> None:
        number = game.round + 1
        if game.tokens_used >= rules.MAX_TOKENS_PER_GAME or game.cost_used >= rules.MAX_COST_PER_GAME:
            game.trace(number).add("refused", code="budget", tokens=game.tokens_used)
            raise GameError(409, "budget", "This game has used its AI budget. Your score is safe - start a new game.")
        # Harness scope: every model call of this round is capped and traced under the round.
        budget = guard.Budget(
            max_calls=rules.MAX_MODEL_CALLS_PER_ROUND,
            max_tokens=min(rules.MAX_TOKENS_PER_ROUND, rules.MAX_TOKENS_PER_GAME - game.tokens_used),
            max_cost=max(0.0, rules.MAX_COST_PER_GAME - game.cost_used),
        )
        try:
            with guard.scope("quiz", f"{game.id}:r{number}", budget, game.owner):
                await game.next_round(self.engine)
        except GameError as exc:
            game.trace(number).add("round_not_started", code=exc.code, scoreboard="unchanged")
            raise
        except Exception as exc:
            if _model_error(exc) is None:
                raise
            game.trace(number).add("round_failed", error=type(_model_error(exc)).__name__, scoreboard="unchanged")
            log_event("WARNING", "round_failed", game="quiz", game_id=game.id, round=game.round + 1,
                      outcome="model_error", error=type(_model_error(exc)).__name__)
            raise GameError(503, "model_unavailable",
                            "The quiz AI did not answer. Your score is safe - start the round again.") from exc
        finally:
            game.tokens_used += budget.tokens
            game.cost_used += budget.cost

    async def create(self, player_id: str, topic: str) -> dict:
        try:
            game = Game(player_id, topic)
        except rules.BadMove as exc:
            log_event("INFO", "request_rejected", game="quiz", reason="bad_topic")
            raise GameError(422, "bad_topic", str(exc)) from exc
        self._games[game.id] = game
        log_event("INFO", "game_created", game="quiz", game_id=game.id, player=player_id)
        async with game.lock:
            try:
                await self._start_round(game)  # round 1 starts straight away
            except GameError as exc:
                return {**game.view(), "notice": exc.message}
        return game.view()

    async def get(self, game_id: str, player_id: str) -> dict:
        game = self._get(game_id, player_id)
        async with game.lock:
            game.expire()
            return game.view()

    async def next(self, game_id: str, player_id: str) -> dict:
        game = self._get(game_id, player_id)
        async with game.lock:
            await self._start_round(game)
            return game.view()

    async def answer(self, game_id: str, player_id: str, choice: int) -> dict:
        game = self._get(game_id, player_id)
        async with game.lock:
            record = game.answer(choice)
            return {**game.view(), "last_round": record}
