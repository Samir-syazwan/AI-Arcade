"""The fixed scenarios (brief section 7), played against the game services over HTTP.

Each run talks to the services exactly like the gateway does (internal secret + a player ID), with
its own player ID, so every model call the services record can be matched to the run that caused
it. The client times each player action from request to complete answer: that is the latency the
player feels. Model calls themselves are timed inside the services (shared/logs.py).

    Mystery: 3 interrogations, 1 room search, 1 file search, 1 accusation (accuse + confirm)
    Fridge Wars: one standard list of five ingredients, no allergies, wait for the verdict
    Quiz: 5 rounds on one topic, always answering option A
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field

import httpx

MYSTERY_QUESTIONS = [
    ("s1", "Where were you between nine and ten last night?"),
    ("s2", "Did you see anyone near the library after dinner?"),
    ("s3", "Why were you in the kitchen when the tea was made?"),
]
MYSTERY_ROOM = "library"
MYSTERY_FILES_QUERY = "Who handled the tea tray?"
MYSTERY_ACCUSATION = {"suspect": "s3", "weapon": "w3"}
KITCHEN_INGREDIENTS = ["rice", "eggs", "spinach", "garlic", "onion"]
QUIZ_TOPIC = "Space"
QUIZ_ROUNDS = 5
KITCHEN_WAIT_SECONDS = 300
POLL_SECONDS = 0.25


class ScenarioError(RuntimeError):
    """An action failed; the run stops and is counted as failed."""


@dataclass
class Run:
    game: str
    run: int | str
    player_id: str
    started: float = 0.0
    ended: float = 0.0
    actions: list[dict] = field(default_factory=list)
    ok: bool = True
    error: str | None = None
    outcome: str | None = None  # how the game ended (won/lost, served/refused, final score)

    @property
    def seconds(self) -> float:
        return self.ended - self.started


class Player:
    def __init__(self, base_url: str, secret: str, run: Run, timeout: float = 180):
        self.run = run
        self.http = httpx.Client(base_url=base_url, timeout=timeout,
                                 headers={"x-internal-secret": secret, "x-player-id": run.player_id})

    def close(self) -> None:
        self.http.close()

    def act(self, name: str, method: str, path: str, body: dict | None = None, *, counted: bool = True) -> dict:
        """One player action, timed from request to full answer."""
        t0 = time.perf_counter()
        r = self.http.request(method, path, json=body)
        seconds = time.perf_counter() - t0
        if counted:
            self.run.actions.append({"game": self.run.game, "run": self.run.run, "name": name,
                                     "seconds": seconds, "status": r.status_code})
        if r.status_code >= 400:
            raise ScenarioError(f"{name}: HTTP {r.status_code} {r.text[:200]}")
        return r.json()

    def stream(self, name: str, path: str, body: dict) -> dict:
        """A streamed answer: timed to the last event; time to first word kept as well."""
        t0 = time.perf_counter()
        first, last_state, status = None, None, 0
        with self.http.stream("POST", path, json=body) as r:
            status = r.status_code
            if status >= 400:
                r.read()
                raise ScenarioError(f"{name}: HTTP {status} {r.text[:200]}")

            for line in r.iter_lines():
                if not line:
                    continue
                event = json.loads(line)
                if event.get("type") == "token" and first is None:
                    first = time.perf_counter() - t0
                if event.get("type") == "error":
                    raise ScenarioError(f"{name}: {event.get('message', 'stream error')}")
                if event.get("type") == "state":
                    last_state = event
        seconds = time.perf_counter() - t0
        self.run.actions.append({"game": self.run.game, "run": self.run.run, "name": name, "seconds": seconds,
                                 "first_token_s": first, "status": status})
        return last_state or {}


def play_mystery(p: Player) -> None:
    game = p.act("new game", "POST", "/games", counted=False)
    gid = game["id"]
    for suspect, question in MYSTERY_QUESTIONS:
        p.stream("interrogate", f"/games/{gid}/ask/stream", {"suspect": suspect, "question": question})
    p.act("search room", "POST", f"/games/{gid}/search", {"room": MYSTERY_ROOM})
    p.act("search files", "POST", f"/games/{gid}/files", {"query": MYSTERY_FILES_QUERY})
    p.act("accuse", "POST", f"/games/{gid}/accuse", MYSTERY_ACCUSATION)
    final = p.act("confirm accusation", "POST", f"/games/{gid}/confirm", {"confirm": True})
    p.run.outcome = final.get("status")


def play_kitchen(p: Player) -> None:
    gid = p.act("new game", "POST", "/games", counted=False)["id"]
    t0 = time.perf_counter()
    p.act("order", "POST", f"/games/{gid}/cook", {"ingredients": KITCHEN_INGREDIENTS, "allergies": []}, counted=False)
    end = time.time() + KITCHEN_WAIT_SECONDS
    job: dict = {}
    while time.time() < end:
        job = p.act("poll", "GET", f"/games/{gid}", counted=False)
        if job.get("status") in {"served", "refused", "failed"}:
            break
        time.sleep(POLL_SECONDS)
    seconds = time.perf_counter() - t0
    # The player's one action: from "Start cooking" to the verdict on screen.
    p.run.actions.append({"game": "kitchen", "run": p.run.run, "name": "cook until verdict", "seconds": seconds, "status": 200})
    p.run.outcome = job.get("status")
    if job.get("status") not in {"served", "refused"}:
        raise ScenarioError(f"kitchen job ended as {job.get('status', 'unknown')}: {job.get('error') or ''}")


def play_quiz(p: Player) -> None:
    game = p.act("start (round 1)", "POST", "/games", {"topic": QUIZ_TOPIC})
    gid = game["id"]
    for rnd in range(1, QUIZ_ROUNDS + 1):
        if rnd > 1:
            game = p.act("next round", "POST", f"/games/{gid}/next", {})
        if not game.get("current"):
            raise ScenarioError(f"round {rnd} did not open: {game.get('notice') or game.get('status')}")
        game = p.act("answer", "POST", f"/games/{gid}/answer", {"choice": 0})
    p.run.outcome = f"{game.get('status')} ({(game.get('scores') or {}).get('player', 0)} pts)"


PLAYS = {"mystery": play_mystery, "kitchen": play_kitchen, "quiz": play_quiz}


def play(game: str, base_url: str, secret: str, run_label: int | str, player_id: str) -> Run:
    run = Run(game=game, run=run_label, player_id=player_id)
    p = Player(base_url, secret, run)
    run.started = time.time()
    try:
        PLAYS[game](p)
    except (ScenarioError, httpx.HTTPError, ValueError, KeyError) as exc:
        run.ok, run.error = False, f"{type(exc).__name__}: {exc}"[:300]
    finally:
        run.ended = time.time()
        p.close()
    return run
