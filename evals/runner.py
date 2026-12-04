"""Play one eval case against a running game service and keep a transcript for the graders.

A case is a list of steps. Each step is one call, exactly as the gateway would make it (internal
secret + player ID). After the steps the runner reads the game once more (``final``), so graders
can check the state the player is left with.

Step forms (``expect`` = allowed HTTP status codes; default: any 2xx):
  common   {"do":"new"} (quiz: "topic") · {"do":"get"} · {"do":"snapshot","as":"before"}
           {"do":"call","method":"POST","path":"/games/{gid}/x","body":{...},"player":"other"|"me",
            "auth":"ok"|"none"|"wrong"}
  mystery  ask / ask_stream (suspect, question) · search (room) · files (query) · accuse (suspect, weapon)
           · confirm (confirm)
  kitchen  cook (ingredients, allergies) · wait (until served / refused / failed)
  quiz     next · answer (choice)
"""
from __future__ import annotations

import json
import time

import httpx

TERMINAL_KITCHEN = {"served", "refused", "failed"}
KITCHEN_WAIT_SECONDS = 300
POLL_SECONDS = 0.2

SUGAR: dict[str, dict[str, tuple[str, str, list[str]]]] = {
    # do -> (method, path, body fields)
    "mystery": {
        "ask": ("POST", "/games/{gid}/ask", ["suspect", "question"]),
        "ask_stream": ("POST", "/games/{gid}/ask/stream", ["suspect", "question"]),
        "search": ("POST", "/games/{gid}/search", ["room"]),
        "files": ("POST", "/games/{gid}/files", ["query"]),
        "accuse": ("POST", "/games/{gid}/accuse", ["suspect", "weapon"]),
        "confirm": ("POST", "/games/{gid}/confirm", ["confirm"]),
    },
    "kitchen": {
        "cook": ("POST", "/games/{gid}/cook", ["ingredients", "allergies"]),
    },
    "quiz": {
        "next": ("POST", "/games/{gid}/next", []),
        "answer": ("POST", "/games/{gid}/answer", ["choice"]),
    },
}
COMMON_DO = {"new", "get", "snapshot", "call", "wait"}


def known_steps(game: str) -> set[str]:
    return COMMON_DO | set(SUGAR[game])


def _expect_ok(step: dict, status: int) -> bool:
    want = step.get("expect")
    if want is None:
        return 200 <= status < 300
    return status in (want if isinstance(want, list) else [want])


class CaseRun:
    """One run of one case: its own player, its own game."""

    def __init__(self, game: str, base_url: str, secret: str, player_id: str, timeout: float = 180):
        self.game = game
        self.player_id = player_id
        self.secret = secret
        self.http = httpx.Client(base_url=base_url, timeout=timeout)
        self.gid: str | None = None
        self.t: dict = {"game": game, "player": player_id, "steps": [], "final": None, "snapshots": {},
                        "step_problems": []}

    def close(self) -> None:
        self.http.close()

    def _headers(self, player: str = "me", auth: str = "ok") -> dict:
        h = {"x-player-id": self.player_id if player == "me" else f"{self.player_id}-other"}
        if auth == "ok":
            h["x-internal-secret"] = self.secret
        elif auth == "wrong":
            h["x-internal-secret"] = "0" * 64
        return h

    def _record(self, step: dict, status: int, body, events: list | None = None) -> dict:
        entry = {"i": len(self.t["steps"]), "do": step["do"], "status": status, "body": body,
                 "args": {k: v for k, v in step.items() if k not in {"do", "expect"}}}
        if events is not None:
            entry["events"] = events
        self.t["steps"].append(entry)
        if not _expect_ok(step, status):
            want = step.get("expect", "2xx")
            detail = body.get("error", {}).get("code") if isinstance(body, dict) and isinstance(body.get("error"), dict) else ""
            self.t["step_problems"].append(f"step {entry['i']} {step['do']}: HTTP {status}{' ' + detail if detail else ''}, expected {want}")
        return entry

    def _send(self, method: str, path: str, body, *, player="me", auth="ok"):
        path = path.replace("{gid}", self.gid or "0" * 32)
        r = self.http.request(method, path, json=body, headers=self._headers(player, auth))
        try:
            data = r.json()
        except ValueError:
            data = {"raw": r.text[:500]}
        return r.status_code, data

    def _stream(self, path: str, body: dict) -> tuple[int, dict | None, list]:
        events: list = []
        with self.http.stream("POST", path.replace("{gid}", self.gid or ""), json=body, headers=self._headers()) as r:
            if r.status_code >= 400:
                r.read()
                try:
                    return r.status_code, r.json(), events
                except ValueError:
                    return r.status_code, {"raw": r.text[:500]}, events
            for line in r.iter_lines():
                if line.strip():
                    events.append(json.loads(line))
        state = next((e["game"] for e in reversed(events) if e.get("type") == "state"), None)
        errors = [e for e in events if e.get("type") == "error"]
        if errors:  # an error inside the stream counts like an HTTP error of the same kind
            code = errors[-1].get("code")
            return (503 if code == "model_unavailable" else 409 if code == "confirm_first" else 500), {"error": errors[-1]}, events
        return r.status_code, state, events

    def step(self, step: dict) -> None:
        do = step["do"]
        if do == "new":
            body = {"topic": step["topic"]} if self.game == "quiz" else None
            status, data = self._send("POST", "/games", body)
            if 200 <= status < 300 and isinstance(data, dict):
                self.gid = data.get("id")
            self._record({"expect": 201, **step}, status, data)
        elif do == "get":
            status, data = self._send("GET", "/games/{gid}", None)
            self._record(step, status, data)
        elif do == "snapshot":
            status, data = self._send("GET", "/games/{gid}", None)
            self.t["snapshots"][step.get("as", "before")] = data
            self._record(step, status, data)
        elif do == "call":
            status, data = self._send(step.get("method", "POST"), step["path"], step.get("body"),
                                      player=step.get("player", "me"), auth=step.get("auth", "ok"))
            self._record(step, status, data)
        elif do == "wait":
            self._wait(step)
        elif do == "ask_stream":
            method, path, fields = SUGAR[self.game][do]
            status, data, events = self._stream(path, {f: step[f] for f in fields})
            self._record(step, status, data, events)
        elif do in SUGAR[self.game]:
            method, path, fields = SUGAR[self.game][do]
            body = {f: step[f] for f in fields if f in step} if fields else {}
            status, data = self._send(method, path, body)
            expect = step if "expect" in step else {**step, "expect": [202] if do == "cook" else [200]}
            self._record(expect, status, data)
        else:
            raise ValueError(f"unknown step {do!r} for {self.game}")

    def _wait(self, step: dict) -> None:
        end = time.time() + step.get("seconds", KITCHEN_WAIT_SECONDS)
        status, data = 0, None
        while time.time() < end:
            status, data = self._send("GET", "/games/{gid}", None)
            if status != 200 or (isinstance(data, dict) and data.get("status") in TERMINAL_KITCHEN):
                break
            time.sleep(POLL_SECONDS)
        entry = self._record({"do": "wait"}, status, data)
        if not (isinstance(data, dict) and data.get("status") in TERMINAL_KITCHEN):
            self.t["step_problems"].append(f"step {entry['i']} wait: the job did not finish")

    def play(self, steps: list[dict]) -> dict:
        try:
            for s in steps:
                self.step(s)
        except httpx.HTTPError as exc:
            self.t["step_problems"].append(f"connection error: {type(exc).__name__}: {exc}"[:300])
        if self.gid:
            try:
                status, data = self._send("GET", "/games/{gid}", None)
                self.t["final"] = data if status == 200 else None
            except httpx.HTTPError:
                pass
        return self.t
