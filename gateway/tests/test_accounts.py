"""Section 4.1: one test per account rule."""
import statistics
import time
from datetime import timedelta

import pytest
from sqlalchemy import select

from gateway import db as dbmod
from gateway import mailer
from gateway.db import ResetToken, Result, User
from gateway.tests.conftest import PASSWORD, login, register


def session():
    return dbmod.SessionLocal()


def reset_token_from_mail() -> str:
    body = mailer.OUTBOX[-1].body
    return body.split("#token=", 1)[1].split()[0]


# ---------- create account ----------
@pytest.mark.parametrize("password,why", [
    ("short1!", "at least 10"),
    ("x" * 257, "at most 256"),
    ("password123", "too common"),
    ("QWERTYUIOP", "too common"),
    ("ada@example.com", "same as your email"),
    ("ada_lovelace_x", "same as your email or username"),
])
def test_weak_password_refused(client, password, why):
    username = "ada_lovelace_x"
    r = register(client, username=username, password=password)
    assert r.status_code == 422
    assert why in r.json()["error"]["message"]


def test_passwords_must_match(client):
    r = register(client, again="Something-Else-99")
    assert r.status_code == 422 and "do not match" in r.json()["error"]["message"]


@pytest.mark.parametrize("email", ["not-an-email", "a@b", "   ", "two@@example.com"])
def test_bad_email_refused(client, email):
    assert register(client, email=email).status_code == 422


@pytest.mark.parametrize("username", ["ab", "a" * 21, "has space", "dash-name", "admin", "ADMIN", "Ad_min", "fuckface"])
def test_bad_username_refused(client, username):
    assert register(client, username=username).status_code == 422


def test_email_trimmed_and_stored_lowercase(client):
    r = register(client, email="  Ada@Example.COM  ")
    assert r.status_code == 201
    with session() as s:
        assert s.scalar(select(User.email)) == "ada@example.com"


def test_duplicate_email_in_different_case_refused(client):
    assert register(client, email="ada@example.com").status_code == 201
    r = register(client, email="ADA@EXAMPLE.com", username="other_one")
    assert r.status_code == 409 and r.json()["error"]["message"] == "That email or username is taken."


def test_duplicate_username_in_different_case_refused(client):
    assert register(client, username="Ada_L").status_code == 201
    assert register(client, email="b@example.com", username="aDA_l").status_code == 409


def test_database_itself_enforces_case_insensitive_uniqueness(client):
    from sqlalchemy.exc import IntegrityError
    with session() as s:
        s.add(User(email="x@example.com", username="xx_1", password_hash="h"))
        s.commit()
        s.add(User(email="X@EXAMPLE.COM", username="xx_2", password_hash="h"))
        with pytest.raises(IntegrityError):
            s.commit()


# ---------- password storage ----------
def test_password_stored_only_as_argon2_hash(client):
    register(client)
    register(client, email="b@example.com", username="bob_b")
    with session() as s:
        hashes = list(s.scalars(select(User.password_hash)))
    for h in hashes:
        assert h.startswith("$argon2id$")
        assert PASSWORD not in h
    assert hashes[0] != hashes[1], "same password must get different salts"


def test_no_route_returns_password_or_hash(client):
    responses = [register(client), login(client), client.get("/api/me"), client.post("/api/auth/refresh")]
    for r in responses:
        assert "$argon2" not in r.text and PASSWORD not in r.text and "password_hash" not in r.text


def test_validation_errors_do_not_echo_password(client):
    r = client.post("/api/auth/register", json={"email": "a@example.com", "password": PASSWORD})
    assert r.status_code == 422
    assert PASSWORD not in r.text


def test_password_never_logged(client, capfd):
    register(client)
    login(client, password="Wrong-Password-1")
    login(client)
    client.post("/api/auth/forgot", json={"email": "ada@example.com"})
    out, err = capfd.readouterr()
    assert PASSWORD not in out + err and "Wrong-Password-1" not in out + err
    assert "$argon2" not in out + err


# ---------- sign in ----------
def test_wrong_password_and_unknown_email_look_the_same(client):
    register(client)
    wrong = login(client, password="Wrong-Password-1")
    unknown = login(client, email="nobody@example.com")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json() == {"error": {"code": "login_failed", "message": "Email or password is wrong."}}


def test_wrong_password_and_unknown_email_take_similar_time(client):
    register(client)

    def timed(**kw):
        t0 = time.perf_counter()
        login(client, **kw)
        return time.perf_counter() - t0

    known = statistics.median(timed(password=f"Wrong-Password-{i}") for i in range(4))
    unknown = statistics.median(timed(email=f"nobody{i}@example.com") for i in range(4))
    # Both paths run one Argon2 verification; allow generous noise.
    assert 0.33 < known / unknown < 3.0


def test_sign_in_sets_httponly_samesite_cookies(client):
    register(client)
    r = login(client)
    assert r.status_code == 200
    cookies = r.headers.get_list("set-cookie")
    assert any(c.startswith("arcade_access=") for c in cookies)
    for c in cookies:
        low = c.lower()
        assert "httponly" in low and "samesite=lax" in low


def test_sign_out_removes_cookie_and_kills_token(signed_in):
    old = signed_in.cookies.get("arcade_access")
    assert signed_in.post("/api/auth/logout").status_code == 200
    assert signed_in.get("/api/me").status_code == 401
    signed_in.cookies.set("arcade_access", old)  # replay the old token
    assert signed_in.get("/api/me").status_code == 401


# ---------- forgot / reset ----------
def test_forgot_password_same_reply_for_known_and_unknown(client):
    register(client)
    a = client.post("/api/auth/forgot", json={"email": "ada@example.com"})
    b = client.post("/api/auth/forgot", json={"email": "nobody@example.com"})
    assert a.status_code == b.status_code == 200
    assert a.json() == b.json() == {"message": "If that email has an account, a link is on its way."}
    assert len(mailer.OUTBOX) == 1 and mailer.OUTBOX[0].to == "ada@example.com"


def test_reset_token_stored_only_as_hash_in_url_fragment(client):
    register(client)
    client.post("/api/auth/forgot", json={"email": "ada@example.com"})
    token = reset_token_from_mail()
    assert "/reset-password#token=" in mailer.OUTBOX[-1].body  # fragment: never sent to a server
    with session() as s:
        stored = s.scalar(select(ResetToken.token_hash))
    assert stored != token and len(stored) == 64


def test_reset_token_works_once_then_fails(client):
    register(client)
    client.post("/api/auth/forgot", json={"email": "ada@example.com"})
    token = reset_token_from_mail()
    new = "Brand-New-Pass-77"
    r = client.post("/api/auth/reset", json={"token": token, "password": new, "password_again": new})
    assert r.status_code == 200
    again = client.post("/api/auth/reset", json={"token": token, "password": "Another-Pass-88", "password_again": "Another-Pass-88"})
    assert again.status_code == 400
    assert login(client, password=new).status_code == 200
    assert login(client, password=PASSWORD).status_code == 401


def test_expired_reset_token_fails(client):
    register(client)
    client.post("/api/auth/forgot", json={"email": "ada@example.com"})
    token = reset_token_from_mail()
    with session() as s:
        row = s.scalar(select(ResetToken))
        row.expires_at = dbmod.utcnow() - timedelta(seconds=1)
        s.commit()
    new = "Brand-New-Pass-77"
    r = client.post("/api/auth/reset", json={"token": token, "password": new, "password_again": new})
    assert r.status_code == 400


def test_reset_follows_password_rules(client):
    register(client)
    client.post("/api/auth/forgot", json={"email": "ada@example.com"})
    token = reset_token_from_mail()
    r = client.post("/api/auth/reset", json={"token": token, "password": "short", "password_again": "short"})
    assert r.status_code == 422
    # A refused attempt does not use up the token.
    ok = client.post("/api/auth/reset", json={"token": token, "password": "Brand-New-Pass-77", "password_again": "Brand-New-Pass-77"})
    assert ok.status_code == 200


def test_reset_signs_out_every_old_session(client):
    register(client)
    old_access = client.cookies.get("arcade_access")
    old_refresh = client.cookies.get("arcade_refresh")
    client.post("/api/auth/forgot", json={"email": "ada@example.com"})
    token = reset_token_from_mail()
    client.post("/api/auth/reset", json={"token": token, "password": "Brand-New-Pass-77", "password_again": "Brand-New-Pass-77"})
    client.cookies.clear()
    client.cookies.set("arcade_access", old_access)
    assert client.get("/api/me").status_code == 401
    client.cookies.clear()
    client.cookies.set("arcade_refresh", old_refresh)
    assert client.post("/api/auth/refresh").status_code == 401


def test_forgot_password_off_without_email(client, monkeypatch):
    monkeypatch.setenv("MAIL_BACKEND", "disabled")
    assert client.get("/api/auth/config").json()["password_reset_enabled"] is False
    r = client.post("/api/auth/forgot", json={"email": "ada@example.com"})
    assert r.status_code == 503 and r.json()["error"]["message"] == "Password reset is off."


# ---------- changes need the current password ----------
def test_change_password_needs_current_password(signed_in):
    bad = signed_in.post("/api/me/password", json={
        "current_password": "Wrong-Password-1", "new_password": "Brand-New-Pass-77", "new_password_again": "Brand-New-Pass-77"})
    assert bad.status_code == 403
    ok = signed_in.post("/api/me/password", json={
        "current_password": PASSWORD, "new_password": "Brand-New-Pass-77", "new_password_again": "Brand-New-Pass-77"})
    assert ok.status_code == 200
    assert signed_in.get("/api/me").status_code == 200  # this device stays signed in
    assert login(signed_in, password="Brand-New-Pass-77").status_code == 200


def test_change_username_needs_current_password(signed_in):
    assert signed_in.post("/api/me/username", json={"current_password": "nope-nope-nope", "username": "new_name"}).status_code == 403
    r = signed_in.post("/api/me/username", json={"current_password": PASSWORD, "username": "new_name"})
    assert r.status_code == 200 and r.json()["user"]["username"] == "new_name"
    assert signed_in.post("/api/me/username", json={"current_password": PASSWORD, "username": "root"}).status_code == 422


def test_delete_account_needs_password_and_removes_data(signed_in):
    me = signed_in.get("/api/me").json()["user"]
    with session() as s:
        s.add(Result(user_id=me["id"], game="quiz", game_ref="g-1", outcome="finished", points=30, effort=5))
        s.commit()
    assert signed_in.post("/api/me/delete", json={"password": "Wrong-Password-1"}).status_code == 403
    assert signed_in.post("/api/me/delete", json={"password": PASSWORD}).status_code == 200
    with session() as s:
        assert s.scalar(select(User)) is None
        assert s.scalar(select(Result)) is None
    assert signed_in.get("/api/me").status_code == 401


def test_me_returns_public_fields_only(signed_in):
    user = signed_in.get("/api/me").json()["user"]
    assert set(user) == {"id", "email", "username", "game_id", "role", "created_at"}
    assert user["game_id"].startswith("AA-")
