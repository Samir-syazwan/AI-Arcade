"""Games: one LangGraph thread per game, saved by a SQLite checkpointer.

Before every action code checks: the game exists and belongs to this player,
it is not finished, no "Are you sure?" is waiting, the input is clean and in
bounds, and the question/token budget has room. Only then does the graph run.
"""
from __future__ import annotations

import queue
import re
import sqlite3
import threading
import uuid
from pathlib import Path
from typing import Iterator

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from harness import guard
from mystery import case, config, graph
from shared.fake_model import ModelError
from shared.logs import log_event

CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
GAME_ID = re.compile(r"[a-f0-9]{32}")
MODEL_DOWN = "The mansion falls silent for a moment (the AI did not answer). Nothing was used up - please try again."


class GameError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def clean_text(text: str, limit: int = config.MAX_QUESTION_LENGTH) -> str:
    """Harness input cleaning: Unicode normalised, control and invisible characters out, spaces
    collapsed, length bounds enforced. Instruction-like text is kept as dialogue and traced."""
    try:
        return guard.clean_text(text if text is not None else "", max_len=limit, min_len=config.MIN_QUESTION_LENGTH)
    except guard.GuardError as exc:
        raise GameError(422, exc.code, exc.message) from exc


class Games:
    def __init__(self, db_path: str | None = None):
        path = db_path or config.checkpoint_path()
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.saver = SqliteSaver(self.conn)
        self.saver.setup()
        self.graph = graph.build_graph(self.saver)
        self._locks: dict[str, threading.Lock] = {}
        self._guard = threading.Lock()

    def close(self) -> None:
        self.conn.close()

    # ---- helpers ----
    @staticmethod
    def _cfg(game_id: str, player_id: str | None = None, request_id: str | None = None) -> dict:
        return {"configurable": {"thread_id": game_id, "player_id": player_id, "request_id": request_id}}

    @staticmethod
    def _scope(game_id: str, player_id: str, values: dict):
        """The harness scope of one action: what is left of the game's token and spending budget,
        and a hard cap on model calls, so a loop in the graph can never run up a bill."""
        budget = guard.Budget(
            max_calls=config.MAX_MODEL_CALLS_PER_ACTION,
            max_tokens=max(0, config.MAX_TOKENS_PER_GAME - values.get("tokens_used", 0)),
            max_cost=max(0.0, config.MAX_COST_PER_GAME - values.get("cost_used", 0.0)),
        )
        return guard.scope("mystery", game_id, budget, player_id)

    @staticmethod
    def _trace_turn(game_id: str, clean: dict) -> None:
        """Trace the action and any instruction-like text in it (kept as dialogue, never obeyed)."""
        text = clean.get("question") or clean.get("query") or ""
        trace = guard.trace_for("mystery", game_id)
        trace.add("action", step=clean["action"], length=len(text), suspect=clean.get("suspect"),
                  room=clean.get("room"))
        signals = guard.injection_signals(text) if text else []
        if signals:
            trace.add("input_flagged", step=clean["action"], signals=signals)

    def _lock(self, game_id: str) -> threading.Lock:
        with self._guard:
            return self._locks.setdefault(game_id, threading.Lock())

    def _snapshot(self, game_id: str, player_id: str):
        if not GAME_ID.fullmatch(game_id or ""):
            raise GameError(404, "not_found", "No such game.")
        snap = self.graph.get_state(self._cfg(game_id))
        # Another player's game looks exactly like a missing one.
        if not snap.values or snap.values.get("owner") != player_id:
            raise GameError(404, "not_found", "No such game.")
        return snap

    @staticmethod
    def _pending(snap) -> dict | None:
        for task in snap.tasks:
            for intr in task.interrupts:
                return intr.value
        return None

    def view(self, snap, game_id: str) -> dict:
        v = snap.values
        searched = set(v.get("rooms_searched", []))
        out = {
            "id": game_id,
            **case.public_view(),
            "rooms": [{**r, "searched": r["id"] in searched} for r in case.public_view()["rooms"]],
            "clues_found": case.clue_texts(v.get("clues_found", [])),
            "history": v.get("history", [])[-config.HISTORY_IN_VIEW:],
            "questions_used": v.get("questions_used", 0),
            "questions_left": max(0, config.MAX_QUESTIONS - v.get("questions_used", 0)),
            "status": v.get("status", "playing"),
            "pending_confirmation": self._pending(snap),
            "verdict": v.get("verdict"),
        }
        if out["status"] in {"won", "lost"}:
            # Read by the gateway, which records it once per game_ref. The page cannot post this.
            out["result"] = {
                "game_ref": f"mystery:{game_id}",
                "outcome": out["status"],
                "points": 1 if out["status"] == "won" else 0,
                "effort": out["questions_used"],
            }
        return out

    # ---- public API ----
    def create(self, player_id: str, request_id: str | None = None) -> dict:
        game_id = uuid.uuid4().hex
        cfg = self._cfg(game_id, player_id, request_id)
        self.graph.invoke(graph.initial_state(player_id), cfg)
        guard.trace_for("mystery", game_id, player_id).add("game_created", player=player_id)
        log_event("INFO", "game_created", request_id, game="mystery", game_id=game_id, player=player_id)
        return self.view(self.graph.get_state(cfg), game_id)

    def get(self, game_id: str, player_id: str) -> dict:
        return self.view(self._snapshot(game_id, player_id), game_id)

    def check_turn(self, game_id: str, player_id: str, turn: dict) -> dict:
        """Validate an action against the rules and current state. Returns the cleaned turn."""
        snap = self._snapshot(game_id, player_id)
        v = snap.values
        if v.get("status") != "playing":
            raise GameError(409, "game_over", "This case is closed. Start a new game.")
        if self._pending(snap):
            raise GameError(409, "confirm_first", "Answer the 'Are you sure?' question first.")
        action = turn.get("action")
        if action == "interrogate":
            if not case.suspect(turn.get("suspect", "")):
                raise GameError(422, "bad_suspect", "Pick one of the five suspects.")
            if v.get("questions_used", 0) >= config.MAX_QUESTIONS:
                raise GameError(409, "no_questions", "You have no questions left. Time to accuse someone.")
            if (v.get("tokens_used", 0) >= config.MAX_TOKENS_PER_GAME
                    or v.get("cost_used", 0.0) >= config.MAX_COST_PER_GAME):
                guard.trace_for("mystery", game_id).add("refused", step=action, code="budget")
                raise GameError(409, "budget", "This case has used its AI budget. Time to accuse someone.")
            return {"action": action, "suspect": turn["suspect"], "question": clean_text(turn.get("question", ""))}
        if action == "search_room":
            if not case.room(turn.get("room", "")):
                raise GameError(422, "bad_room", "Pick one of the four rooms.")
            return {"action": action, "room": turn["room"]}
        if action == "consult_files":
            return {"action": action, "query": clean_text(turn.get("query", ""))}
        if action == "accuse":
            if not case.suspect(turn.get("suspect", "")) or not case.weapon(turn.get("weapon", "")):
                raise GameError(422, "bad_accusation", "Pick one suspect and one weapon.")
            return {"action": action, "suspect": turn["suspect"], "weapon": turn["weapon"]}
        raise GameError(422, "bad_action", "Unknown action.")

    def act(self, game_id: str, player_id: str, turn: dict, request_id: str | None = None) -> dict:
        with self._lock(game_id):
            clean = self.check_turn(game_id, player_id, turn)
            cfg = self._cfg(game_id, player_id, request_id)
            self._trace_turn(game_id, clean)
            try:
                with self._scope(game_id, player_id, self.graph.get_state(cfg).values):
                    self.graph.invoke({"turn": clean}, cfg)
            except (ModelError, TimeoutError) as exc:
                guard.trace_for("mystery", game_id).add("action_failed", step=clean["action"],
                                                         error=type(exc).__name__, state="unchanged")
                log_event("WARNING", "action_failed", request_id, game="mystery", game_id=game_id,
                          step=clean["action"], outcome="model_error", error=type(exc).__name__)
                raise GameError(503, "model_unavailable", MODEL_DOWN) from exc
            log_event("INFO", "action", request_id, game="mystery", game_id=game_id, step=clean["action"], player=player_id)
            view = self.view(self.graph.get_state(cfg), game_id)
            if view["pending_confirmation"]:
                guard.trace_for("mystery", game_id).add("confirmation_asked", suspect=clean.get("suspect"))
            return view

    def stream_question(self, game_id: str, player_id: str, turn: dict, request_id: str | None = None) -> Iterator[dict]:
        """Validate first (so errors are proper HTTP answers), then yield tokens and the final view."""
        clean = self.check_turn(game_id, player_id, {**turn, "action": "interrogate"})
        lock = self._lock(game_id)
        cfg = self._cfg(game_id, player_id, request_id)
        events: queue.Queue = queue.Queue()
        done = object()

        def run() -> None:
            # The graph runs to the end on its own thread, holding the game lock, even if the
            # player disconnects mid-reply. The lock is never held across a paused generator.
            with lock:
                try:
                    snap = self.graph.get_state(cfg)
                    if self._pending(snap):  # re-check now that we hold the lock
                        events.put({"type": "error", "code": "confirm_first", "message": "Answer the 'Are you sure?' question first."})
                        return
                    self._trace_turn(game_id, clean)
                    so_far, withheld = "", False
                    with self._scope(game_id, player_id, snap.values):
                        for msg, meta in self.graph.stream({"turn": clean}, cfg, stream_mode="messages"):
                            if meta.get("langgraph_node") == "interrogate" and getattr(msg, "content", ""):
                                # The output check also runs on the words as they arrive: once the reply
                                # turns into a verdict claim, nothing more is sent and the page is told to
                                # drop what it has; the checked reply comes in the final state.
                                so_far += msg.content
                                if not withheld and graph.SOLVED_CLAIM.search(so_far):
                                    withheld = True
                                    events.put({"type": "retract"})
                                if not withheld:
                                    events.put({"type": "token", "text": msg.content})
                    events.put({"type": "state", "game": self.view(self.graph.get_state(cfg), game_id)})
                except (ModelError, TimeoutError) as exc:
                    guard.trace_for("mystery", game_id).add("action_failed", step="interrogate",
                                                             error=type(exc).__name__, state="unchanged")
                    log_event("WARNING", "action_failed", request_id, game="mystery", game_id=game_id,
                              step="interrogate", outcome="model_error", error=type(exc).__name__)
                    events.put({"type": "error", "code": "model_unavailable", "message": MODEL_DOWN})
                except Exception as exc:  # never leave the reader waiting
                    log_event("ERROR", "action_failed", request_id, game="mystery", game_id=game_id,
                              step="interrogate", outcome="error", error=type(exc).__name__)
                    events.put({"type": "error", "code": "server_error", "message": "Something went wrong. Please try again."})
                finally:
                    events.put(done)

        threading.Thread(target=run, daemon=True, name=f"mystery-{game_id[:8]}").start()

        def reader() -> Iterator[dict]:
            while (item := events.get()) is not done:
                yield item

        return reader()

    def confirm(self, game_id: str, player_id: str, yes: bool, request_id: str | None = None) -> dict:
        with self._lock(game_id):
            snap = self._snapshot(game_id, player_id)
            if not self._pending(snap):
                raise GameError(409, "nothing_to_confirm", "There is no accusation waiting for an answer.")
            cfg = self._cfg(game_id, player_id, request_id)
            self.graph.invoke(Command(resume={"confirm": bool(yes)}), cfg)
            view = self.view(self.graph.get_state(cfg), game_id)
            guard.trace_for("mystery", game_id).add("accusation", confirmed=bool(yes),
                                                     outcome=view["status"] if yes else "withdrawn")
            log_event("INFO", "accusation", request_id, game="mystery", game_id=game_id, player=player_id,
                      outcome=view["status"] if yes else "withdrawn")
            return view
