"""End to end: gateway -> the three REAL game services, practice model only (no paid calls).

Starts mystery (conda/root interpreter), kitchen and quiz (their own .venv) with
uvicorn on free ports, then plays one game of each through the gateway.

Off by default because it starts three processes. Run with:
    ARCADE_INTEGRATION=1 pytest gateway/tests/test_integration.py
Skipped if a service's interpreter is missing.
"""
from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

from gateway import results
from gateway.tests.conftest import register

ROOT = Path(__file__).resolve().parents[2]
SERVICES = ROOT / "services"
VENV_PY = "Scripts/python.exe" if os.name == "nt" else "bin/python"
INTERPRETERS = {
    "mystery": Path(os.environ.get("MYSTERY_PYTHON", sys.executable)),
    "kitchen": Path(os.environ.get("KITCHEN_PYTHON", SERVICES / "kitchen" / ".venv" / VENV_PY)),
    "quiz": Path(os.environ.get("QUIZ_PYTHON", SERVICES / "quiz" / ".venv" / VENV_PY)),
}
SECRET = os.environ["INTERNAL_SECRET"]  # set by conftest

pytestmark = [
    pytest.mark.skipif(os.environ.get("ARCADE_INTEGRATION") != "1", reason="set ARCADE_INTEGRATION=1"),
    pytest.mark.skipif(not all(p.exists() for p in INTERPRETERS.values()), reason="a service interpreter is missing"),
]


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _wait(url: str, proc: subprocess.Popen, seconds: float = 90) -> None:
    end = time.time() + seconds
    while time.time() < end:
        if proc.poll() is not None:
            raise RuntimeError(f"{url} exited with code {proc.returncode}")
        try:
            if httpx.get(url, timeout=2).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.5)
    raise RuntimeError(f"{url} did not start in {seconds}s")


@pytest.fixture(scope="module")
def live(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("services")
    env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(ROOT), str(SERVICES)]), "LLM_PROVIDER": "fake",
           "FAKE_MODE": "ok", "INTERNAL_SECRET": SECRET, "MYSTERY_DB": str(tmp / "mystery.db"),
           "KITCHEN_DB": str(tmp / "kitchen.db"), "PYTHONIOENCODING": "utf-8"}
    env.pop("LOG_DIR", None)
    procs, urls = {}, {}
    try:
        for game, python in INTERPRETERS.items():
            port = _free_port()
            log = open(tmp / f"{game}.log", "wb")
            procs[game] = subprocess.Popen(
                [str(python), "-m", "uvicorn", f"{game}.main:app", "--host", "127.0.0.1", "--port", str(port)],
                cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
            urls[game] = f"http://127.0.0.1:{port}"
        for game, url in urls.items():
            _wait(f"{url}/health", procs[game])
        saved = {g: os.environ.get(f"{g.upper()}_URL") for g in urls}
        for game, url in urls.items():
            os.environ[f"{game.upper()}_URL"] = url
        yield {"urls": urls, "procs": procs, "logs": tmp}
        for game, value in saved.items():
            if value is None:
                os.environ.pop(f"{game.upper()}_URL", None)
            else:
                os.environ[f"{game.upper()}_URL"] = value
    finally:
        for proc in procs.values():
            proc.terminate()
        for proc in procs.values():
            try:
                proc.wait(10)
            except subprocess.TimeoutExpired:
                proc.kill()


@pytest.fixture
def player(client, live):
    results.clear_cache()
    assert register(client).status_code == 201
    return client


def test_services_refuse_direct_calls(live):
    for game, url in live["urls"].items():
        r = httpx.post(f"{url}/games", json={"topic": "Space"}, headers={"x-player-id": "AA-HACKER00"})
        assert r.status_code == 403, game
        r = httpx.post(f"{url}/games", json={"topic": "Space"},
                       headers={"x-player-id": "AA-HACKER00", "x-internal-secret": "wrong" * 10})
        assert r.status_code == 403, game


def test_mystery_through_the_gateway(player):
    game = player.post("/api/games/mystery/games").json()
    gid = game["id"]
    r = player.post(f"/api/games/mystery/games/{gid}/ask/stream", json={"suspect": "s1", "question": "Where were you?"})
    assert r.status_code == 200
    kinds = [line.split('"type": "')[1].split('"')[0] for line in r.text.splitlines() if line]
    assert "token" in kinds and kinds[-1] == "state"
    assert player.post(f"/api/games/mystery/games/{gid}/search", json={"room": "library"}).status_code == 200
    r = player.post(f"/api/games/mystery/games/{gid}/accuse", json={"suspect": "s3", "weapon": "w3"})
    assert r.status_code == 200 and r.json()["pending_confirmation"]
    assert player.get("/api/leaderboard/mystery").json()["players"] == 0  # not over until confirmed
    r = player.post(f"/api/games/mystery/games/{gid}/confirm", json={"confirm": True})
    assert r.status_code == 200 and r.json()["status"] == "won"
    player.get(f"/api/games/mystery/games/{gid}")  # reloading does not count it twice
    board = player.get("/api/leaderboard/mystery").json()
    assert board["players"] == 1 and board["entries"][0]["score"] == 1 and board["entries"][0]["you"]


def test_kitchen_through_the_gateway(player):
    gid = player.post("/api/games/kitchen/games").json()["id"]
    r = player.post(f"/api/games/kitchen/games/{gid}/cook",
                    json={"ingredients": ["rice", "egg", "spring onion"], "allergies": []})
    assert r.status_code == 202, r.text
    end, job = time.time() + 120, {}
    while time.time() < end:
        job = player.get(f"/api/games/kitchen/games/{gid}").json()
        if job["status"] in {"served", "refused", "failed"}:
            break
        time.sleep(0.5)
    assert job["status"] == "served", job
    board = player.get("/api/leaderboard/kitchen").json()
    assert board["players"] == 1 and board["entries"][0]["score"] == job["result"]["points"] > 0


def test_quiz_through_the_gateway(player):
    topics = player.get("/api/games/quiz/topics")
    assert topics.status_code == 200
    game = player.post("/api/games/quiz/games", json={"topic": "Space"}).json()
    gid = game["id"]
    for rnd in range(1, 6):
        if rnd > 1:
            game = player.post(f"/api/games/quiz/games/{gid}/next").json()
        cur = game["current"]
        assert "correct" not in cur and "picks" not in cur  # the key stays on the service
        choice = cur["options"].index("Mars")  # the practice question is always about Mars
        game = player.post(f"/api/games/quiz/games/{gid}/answer", json={"choice": choice}).json()
    assert game["status"] == "finished" and game["scores"]["player"] == 50
    r = player.post(f"/api/games/quiz/games/{gid}/answer", json={"choice": 0})
    assert r.status_code == 409 and r.json()["error"]["code"] in {"already_answered", "no_round"}
    boards = {g: player.get(f"/api/leaderboard/{g}").json() for g in ("mystery", "kitchen", "quiz")}
    assert boards["quiz"]["entries"][0]["score"] == 50
    assert boards["mystery"]["players"] == 0 and boards["kitchen"]["players"] == 0  # fresh DB, own board only


def test_other_players_games_look_missing(player, client):
    gid = player.post("/api/games/kitchen/games").json()["id"]
    client.post("/api/auth/logout")
    assert register(client, email="eve@example.com", username="eve_x").status_code == 201
    r = client.get(f"/api/games/kitchen/games/{gid}")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"


def test_game_secrets_never_reach_the_page(player, live):
    """Brief 4.4 on the real services: no killer, no suspect secrets, no quiz key, no internal secret."""
    import json as _json
    case = _json.loads((SERVICES / "mystery" / "data" / "case.json").read_text(encoding="utf-8"))
    hidden = [s["hides"] for s in case["suspects"]]
    seen: list[str] = []
    player.event_hooks["response"] = [lambda r: (r.read(), seen.append(r.text))]

    gid = player.post("/api/games/mystery/games").json()["id"]
    player.post(f"/api/games/mystery/games/{gid}/ask/stream", json={"suspect": "s3", "question": "Do you owe anyone money?"})
    player.post(f"/api/games/mystery/games/{gid}/files", json={"query": "tea"})
    player.post(f"/api/games/mystery/games/{gid}/search", json={"room": "kitchen"})
    player.post(f"/api/games/mystery/games/{gid}/accuse", json={"suspect": "s1", "weapon": "w1"})  # pending, not judged
    player.get(f"/api/games/mystery/games/{gid}")
    q = player.post("/api/games/quiz/games", json={"topic": "Space"}).json()
    player.get(f"/api/games/quiz/games/{q['id']}")
    player.event_hooks["response"] = []

    text = "\n".join(seen)
    assert '"killer"' not in text and "solution" not in text.lower()
    assert not any(h in text for h in hidden)
    assert SECRET not in text and "Traceback" not in text
    for body in seen:
        if body.startswith("{") and '"current"' in body:
            current = _json.loads(body).get("current") or {}
            assert "correct" not in current and "picks" not in current


def test_one_service_down_others_still_work(player, live):
    proc = live["procs"]["quiz"]
    proc.terminate()
    proc.wait(10)
    r = player.get("/api/games/quiz/topics")
    assert r.status_code == 503 and r.json()["error"]["code"] == "game_unavailable"
    assert player.post("/api/games/mystery/games").status_code == 201
    assert player.post("/api/games/kitchen/games").status_code == 201
