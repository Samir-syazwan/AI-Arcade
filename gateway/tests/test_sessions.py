"""Section 4.2: JWT checks, refresh rotation, revocation and server-side rate limits."""
import base64
import json
import time

import fakeredis
import jwt
import pytest

from gateway import config, limits
from gateway.tests.conftest import PASSWORD, login, register

SECRET = "test-only-jwt-secret-0123456789abcdef0123456789"


def claims_of(client) -> dict:
    return jwt.decode(client.cookies.get("arcade_access"), SECRET, algorithms=["HS256"])


def use_token(client, token):
    client.cookies.clear()
    client.cookies.set("arcade_access", token)
    return client.get("/api/me")


# ---------- token contents ----------
def test_access_token_has_required_claims_and_nothing_private(signed_in):
    c = claims_of(signed_in)
    assert set(c) == {"sub", "iat", "exp", "jti", "role", "ver"}
    assert 14 * 60 <= c["exp"] - c["iat"] <= 15 * 60
    raw = base64.urlsafe_b64decode(signed_in.cookies.get("arcade_access").split(".")[1] + "==").decode()
    assert "@" not in raw and PASSWORD not in raw


# ---------- refused tokens ----------
def test_signed_out_call_returns_401(client):
    r = client.get("/api/me")
    assert r.status_code == 401 and r.json()["error"]["code"] == "not_signed_in"


def test_tampered_token_refused(signed_in):
    token = signed_in.cookies.get("arcade_access")
    head, body, sig = token.split(".")
    payload = json.loads(base64.urlsafe_b64decode(body + "=="))
    payload["role"] = "admin"
    forged = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")
    assert use_token(signed_in, f"{head}.{forged}.{sig}").status_code == 401


def test_alg_none_token_refused(signed_in):
    c = claims_of(signed_in)
    none_token = jwt.encode(c, key=None, algorithm="none") if hasattr(jwt, "encode") else None
    assert use_token(signed_in, none_token).status_code == 401


def test_token_signed_with_other_secret_refused(signed_in):
    c = claims_of(signed_in)
    assert use_token(signed_in, jwt.encode(c, "another-secret-another-secret-123456", algorithm="HS256")).status_code == 401


def test_token_with_other_algorithm_refused(signed_in):
    c = claims_of(signed_in)
    assert use_token(signed_in, jwt.encode(c, SECRET, algorithm="HS512")).status_code == 401


def test_expired_token_refused(signed_in):
    c = claims_of(signed_in)
    c["iat"], c["exp"] = int(time.time()) - 3600, int(time.time()) - 60
    assert use_token(signed_in, jwt.encode(c, SECRET, algorithm="HS256")).status_code == 401


def test_token_missing_claim_refused(signed_in):
    c = claims_of(signed_in)
    del c["jti"]
    assert use_token(signed_in, jwt.encode(c, SECRET, algorithm="HS256")).status_code == 401


def test_cancelled_token_refused_after_sign_out_everywhere(client):
    register(client)
    phone = client.cookies.get("arcade_access")
    login(client)  # a second device
    assert client.post("/api/auth/logout-all").status_code == 200
    assert use_token(client, phone).status_code == 401


def test_token_of_deleted_player_refused(signed_in):
    token = signed_in.cookies.get("arcade_access")
    signed_in.post("/api/me/delete", json={"password": PASSWORD})
    assert use_token(signed_in, token).status_code == 401


# ---------- refresh rotation ----------
def test_refresh_rotates_tokens(signed_in):
    old = signed_in.cookies.get("arcade_refresh")
    r = signed_in.post("/api/auth/refresh")
    assert r.status_code == 200
    assert signed_in.cookies.get("arcade_refresh") != old
    assert signed_in.get("/api/me").status_code == 200


def test_reused_refresh_token_revokes_family(signed_in):
    stolen = signed_in.cookies.get("arcade_refresh")
    signed_in.post("/api/auth/refresh")
    fresh = signed_in.cookies.get("arcade_refresh")
    signed_in.cookies.clear()
    signed_in.cookies.set("arcade_refresh", stolen)
    assert signed_in.post("/api/auth/refresh").status_code == 401  # reuse detected
    signed_in.cookies.clear()
    signed_in.cookies.set("arcade_refresh", fresh)
    assert signed_in.post("/api/auth/refresh").status_code == 401  # whole family is dead


def test_logout_revokes_refresh_token(signed_in):
    refresh = signed_in.cookies.get("arcade_refresh")
    signed_in.post("/api/auth/logout")
    signed_in.cookies.set("arcade_refresh", refresh)
    assert signed_in.post("/api/auth/refresh").status_code == 401


# ---------- rate limits ----------
class Clock:
    def __init__(self, monkeypatch):
        self.now = time.time()
        monkeypatch.setattr(limits.time, "time", lambda: self.now)

    def advance(self, seconds):
        self.now += seconds


@pytest.fixture(params=["memory", "redis"])
def any_backend(request, client):
    if request.param == "redis":
        limits.set_backend(limits.RedisBackend(fakeredis.FakeRedis(decode_responses=True)))
    return request.param


def test_sixth_wrong_password_gets_429_then_works_after_wait(client, any_backend, monkeypatch):
    clock = Clock(monkeypatch)
    register(client)
    for _ in range(5):
        assert login(client, password="Wrong-Password-1").status_code == 401
    sixth = login(client, password="Wrong-Password-1")
    assert sixth.status_code == 429
    retry = int(sixth.headers["Retry-After"])
    assert 0 < retry <= 900
    assert f"Try again in {retry} seconds" in sixth.json()["error"]["message"]
    # Even the right password is refused while locked out: the limiter runs first.
    assert login(client).status_code == 429
    clock.advance(retry + 1)
    assert login(client).status_code == 200


def test_login_limit_is_per_email(client, monkeypatch):
    Clock(monkeypatch)
    register(client)
    register(client, email="b@example.com", username="bob_b")
    for _ in range(6):
        login(client, password="Wrong-Password-1")
    assert login(client, email="b@example.com").status_code == 200


def test_register_limit_per_ip(client, any_backend, monkeypatch):
    Clock(monkeypatch)
    for i in range(10):
        assert register(client, email=f"p{i}@example.com", username=f"player_{i}").status_code == 201
    r = register(client, email="p10@example.com", username="player_10")
    assert r.status_code == 429 and "Retry-After" in r.headers


def test_forgot_limit(client, monkeypatch):
    Clock(monkeypatch)
    for _ in range(3):
        assert client.post("/api/auth/forgot", json={"email": "x@example.com"}).status_code == 200
    assert client.post("/api/auth/forgot", json={"email": "x@example.com"}).status_code == 429


def test_spoofed_forwarded_for_is_ignored(client, monkeypatch):
    """A client cannot dodge the IP limit by inventing X-Forwarded-For."""
    Clock(monkeypatch)
    for i in range(10):
        client.post("/api/auth/register", headers={"X-Forwarded-For": f"10.0.0.{i}"}, json={
            "email": f"p{i}@example.com", "username": f"player_{i}", "password": PASSWORD, "password_again": PASSWORD})
    r = client.post("/api/auth/register", headers={"X-Forwarded-For": "10.9.9.9"}, json={
        "email": "z@example.com", "username": "player_z", "password": PASSWORD, "password_again": PASSWORD})
    assert r.status_code == 429


def test_forwarded_for_trusted_from_own_proxy(client, monkeypatch):
    monkeypatch.setenv("TRUSTED_PROXIES", "testclient")
    Clock(monkeypatch)
    for i in range(11):
        r = client.post("/api/auth/register", headers={"X-Forwarded-For": f"10.0.0.{i}"}, json={
            "email": f"p{i}@example.com", "username": f"player_{i}", "password": PASSWORD, "password_again": PASSWORD})
        assert r.status_code == 201  # each real client IP has its own bucket


def test_action_limit_and_daily_budget_helpers(monkeypatch):
    Clock(monkeypatch)
    limits.set_backend(limits.MemoryBackend())
    for _ in range(config.LIMITS["action"][0]):
        limits.take("action", "player-1")
    with pytest.raises(limits.ApiError) as exc:
        limits.take("action", "player-1")
    assert exc.value.status_code == 429
    limits.take("action", "player-2")  # other players are unaffected
    monkeypatch.setattr(config, "DAILY_MODEL_ACTIONS", 2)
    limits.take_daily_model_action("player-1")
    limits.take_daily_model_action("player-1")
    with pytest.raises(limits.ApiError) as exc:
        limits.take_daily_model_action("player-1")
    assert exc.value.code == "daily_budget" and exc.value.headers["Retry-After"]
    limits.set_backend(None)


# ---------- headers ----------
def test_private_responses_not_cached_and_hardened(signed_in):
    r = signed_in.get("/api/me")
    assert r.headers["Cache-Control"] == "no-store"
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["X-Request-ID"].startswith("req_")


def test_foreign_origin_refused_for_state_changes(client):
    r = client.post("/api/auth/login", headers={"Origin": "https://evil.example"},
                    json={"email": "a@example.com", "password": PASSWORD})
    assert r.status_code == 403


def test_unknown_error_has_no_stack_trace(client):
    r = client.get("/api/does-not-exist")
    assert r.status_code == 404 and "Traceback" not in r.text


# ---------- a Redis that refuses us (wrong instance, needs a password, or down) ----------
class _RefusingRedis:
    """Looks like a redis client; every command fails the way a password-protected Redis does."""

    def __init__(self, exc):
        self.exc = exc

    def register_script(self, _script):
        def run(**_kw):
            raise self.exc
        return run

    def delete(self, *_a):
        raise self.exc

    def ping(self):
        raise self.exc


@pytest.mark.parametrize("exc_name", ["AuthenticationError", "ConnectionError"])
def test_unusable_redis_fails_closed_with_a_clear_503(signed_in, exc_name, caplog):
    import redis

    exc = getattr(redis.exceptions, exc_name)("HELLO must be called with the client already authenticated")
    limits.set_backend(limits.RedisBackend(_RefusingRedis(exc)))
    r = signed_in.get("/api/leaderboard/mystery")
    assert r.status_code == 503 and r.json()["error"]["code"] == "limits_unavailable"
    # Login is limited too: refused, never let through unchecked.
    r = login(signed_in)
    assert r.status_code == 503
    log = caplog.text
    assert "rate_limit_backend_error" in log and "Traceback" not in log
    assert limits.RedisBackend(_RefusingRedis(exc)).ping()  # the start-up check reports it


def test_working_redis_still_counts(signed_in):
    limits.set_backend(limits.RedisBackend(fakeredis.FakeRedis(decode_responses=True)))
    assert signed_in.get("/api/leaderboard/mystery").status_code == 200
