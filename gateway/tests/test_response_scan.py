"""Brief 4.4: "A test scans every response for these."

Every response the gateway sends during a full tour of its routes (accounts, sessions, reset,
games through the proxy, leaderboards, errors) is recorded, then searched for anything that
must never reach a page: passwords, password/token hashes, reset tokens, the internal secret,
the JWT secret, a model key, another player's email, stack traces. Session cookies are allowed
only in Set-Cookie, so that header is the one exception.
"""
from __future__ import annotations

import re

import httpx
import pytest
from fastapi.testclient import TestClient

from gateway import db, limits, mailer, proxy, results
from gateway.db import RefreshToken, ResetToken, User
from gateway.main import app
from gateway.tests.conftest import PASSWORD

GID = "d" * 32
MODEL_KEY = "sk-test-scan-0123456789abcdefghijklmnop"
NEW_PASSWORD = "Brand-New-Secret-77"
B_PASSWORD = "Other-Player-Pass-55"
STACK = re.compile(r"Traceback \(most recent call last\)|File \"[^\"]+\.py\", line \d+|sqlalchemy\.exc|psycopg")


class Recorder:
    def __init__(self):
        self.seen: list[tuple[str, int, str]] = []  # (who/url, status, headers + body)

    def hook(self, label: str):
        def _record(response: httpx.Response) -> None:
            response.read()
            headers = "\n".join(f"{k}: {v}" for k, v in response.headers.items() if k.lower() != "set-cookie")
            self.seen.append((f"{label} {response.request.method} {response.request.url.path}",
                              response.status_code, headers + "\n" + response.text))
        return _record


def service(request: httpx.Request) -> httpx.Response:
    """Stand-in game services, including one that crashes with a stack trace and a key in it."""
    path = request.url.path
    if path.endswith("/crash"):
        return httpx.Response(500, text=f'Traceback (most recent call last):\n  File "/srv/app.py", line 9\n{MODEL_KEY}')
    if path.endswith("/answer"):
        return httpx.Response(409, json={"error": {"code": "already_answered", "message": "You already answered this round."}})
    if path == f"/games/{GID}":
        return httpx.Response(200, json={"id": GID, "status": "finished", "result": {
            "game_ref": f"quiz:{GID}", "outcome": "finished", "points": 30, "effort": 5}})
    return httpx.Response(200, json={"id": GID, "status": "playing"})


@pytest.fixture
def tour(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", MODEL_KEY)
    limits.set_backend(limits.MemoryBackend())
    mailer.OUTBOX.clear()
    results.clear_cache()
    proxy.set_transport(httpx.MockTransport(service))
    rec = Recorder()
    with TestClient(app) as a, TestClient(app) as b:
        a.event_hooks["response"] = [rec.hook("A")]
        b.event_hooks["response"] = [rec.hook("B")]
        yield rec, a, b
    proxy.set_transport(None)
    limits.set_backend(None)


def test_no_response_carries_a_secret(tour):
    rec, a, b = tour
    # ---- accounts and sessions ----
    a.get("/api/health")
    a.get("/api/auth/config")
    a.get("/api/me")  # 401
    assert a.post("/api/auth/register", json={"email": "ada@example.com", "username": "ada_l", "password": PASSWORD,
                                              "password_again": PASSWORD}).status_code == 201
    assert b.post("/api/auth/register", json={"email": "bob.secret@example.com", "username": "bob_b",
                                              "password": B_PASSWORD, "password_again": B_PASSWORD}).status_code == 201
    a.post("/api/auth/register", json={"email": "ADA@example.com", "username": "ada_2", "password": PASSWORD,
                                       "password_again": PASSWORD})  # duplicate
    a.post("/api/auth/register", json={"email": "x@example.com", "username": "x_x", "password": "short",
                                       "password_again": "short"})  # weak
    a.post("/api/auth/login", json={"email": "ada@example.com", "password": "wrong-password-1"})
    a.post("/api/auth/login", json={"email": "nobody@example.com", "password": "wrong-password-1"})
    a.post("/api/auth/login", json={"email": "ada@example.com", "password": PASSWORD})
    a.get("/api/me")
    a.post("/api/auth/refresh")
    a.post("/api/me/username", json={"current_password": PASSWORD, "username": "ada_new"})
    a.post("/api/me/username", json={"current_password": "wrong", "username": "bob_b"})
    a.post("/api/auth/login", content=b"{broken json", headers={"content-type": "application/json"})
    a.post("/api/auth/login", json={"email": ["not", "a", "string"], "password": PASSWORD + "-in-a-422"})

    # ---- forgot / reset ----
    a.post("/api/auth/forgot", json={"email": "ada@example.com"})
    a.post("/api/auth/forgot", json={"email": "nobody@example.com"})
    token = re.search(r"#token=([^\s]+)", mailer.OUTBOX[-1].body).group(1)
    a.post("/api/auth/reset", json={"token": "x" * 40, "password": NEW_PASSWORD, "password_again": NEW_PASSWORD})
    a.post("/api/auth/reset", json={"token": token, "password": NEW_PASSWORD, "password_again": NEW_PASSWORD})
    a.post("/api/auth/reset", json={"token": token, "password": NEW_PASSWORD, "password_again": NEW_PASSWORD})
    a.post("/api/auth/login", json={"email": "ada@example.com", "password": NEW_PASSWORD})

    # ---- games and boards ----
    a.post("/api/games/quiz/games", json={"topic": "Space"})
    a.get(f"/api/games/quiz/games/{GID}")
    a.post(f"/api/games/quiz/games/{GID}/answer", json={"choice": 1})
    a.get("/api/games/quiz/crash")  # not on the allow-list
    proxy.ROUTES["quiz"].append(proxy._r("GET", "crash"))  # a listed route whose service crashes
    try:
        a.get("/api/games/quiz/crash")
    finally:
        proxy.ROUTES["quiz"].pop()
    a.get("/api/leaderboard/quiz")
    b.get("/api/leaderboard/quiz")
    a.post("/api/leaderboard/quiz", json={"points": 50})
    a.get("/api/leaderboard/chess")
    a.post("/api/auth/logout-all")
    a.get("/api/me")

    # ---- what must never appear ----
    with db.SessionLocal() as s:
        hashes = [u.password_hash for u in s.query(User).all()]
        hashes += [t.token_hash for t in s.query(RefreshToken).all()]
        hashes += [t.token_hash for t in s.query(ResetToken).all()]
    import os
    forbidden = {
        "password": PASSWORD, "new password": NEW_PASSWORD, "B's password": B_PASSWORD,
        "reset token": token, "internal secret": os.environ["INTERNAL_SECRET"], "JWT secret": os.environ["JWT_SECRET"],
        "model key": MODEL_KEY, **{f"hash {i}": h for i, h in enumerate(hashes)},
    }
    assert len(rec.seen) >= 33  # every call above was recorded
    assert scan(rec.seen, forbidden) == []


def scan(seen, forbidden: dict) -> list[str]:
    problems = []
    for where, status, text in seen:
        for name, value in forbidden.items():
            if value and value in text:
                problems.append(f"{where} ({status}) contains the {name}")
        if "$argon2" in text:
            problems.append(f"{where} ({status}) contains an Argon2 hash")
        if STACK.search(text):
            problems.append(f"{where} ({status}) contains a stack trace")
        if where.startswith("A ") and "bob.secret@example.com" in text:
            problems.append(f"{where} ({status}) shows another player's email")
        if status >= 400 and '"error"' not in text:
            problems.append(f"{where} ({status}) is not in the error shape")
    return problems


def test_scanner_catches_planted_leaks():
    """The scan above is only worth something if it can fail."""
    planted = [
        ("A GET /x", 200, f'{{"note": "{PASSWORD}"}}'),
        ("A GET /y", 200, '{"h": "$argon2id$v=19$m=65536"}'),
        ("A GET /z", 500, 'Traceback (most recent call last):\n  File "/srv/a.py", line 3'),
        ("A GET /w", 200, '{"email": "bob.secret@example.com"}'),
        ("A GET /v", 200, '{"ok": true}'),
    ]
    found = scan(planted, {"password": PASSWORD})
    assert len(found) == 5  # password, hash, trace, other email, and the 500 not in the error shape
    assert not any("/v" in f for f in found)


def test_private_answers_are_not_cached(tour):
    rec, a, _ = tour
    a.post("/api/auth/register", json={"email": "ada@example.com", "username": "ada_l", "password": PASSWORD,
                                       "password_again": PASSWORD})
    for path in ("/api/me", "/api/leaderboard/quiz", f"/api/games/quiz/games/{GID}"):
        r = a.get(path)
        assert r.headers["cache-control"] == "no-store", path


def test_no_secret_in_a_url():
    """Every route takes secrets in the body or a cookie; none has a path or query parameter for them."""
    secret_words = re.compile(r"password|token|secret|email|key", re.I)
    for route in app.routes:
        path = getattr(route, "path", "")
        params = re.findall(r"\{([^}]+)\}", path)
        assert not any(secret_words.search(p) for p in params), path
        for dep in getattr(getattr(route, "dependant", None), "query_params", []):
            assert not secret_words.search(dep.name), (path, dep.name)
