"""Account and session routes. Paths match what Nuxt forwards (``/api/...``)."""
from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from gateway import accounts, config, limits, mailer, results, security
from gateway.accounts import AccountError
from gateway.db import User, get_db
from gateway.errors import ApiError

router = APIRouter(prefix="/api")

# Generous schema caps stop huge payloads; the real rules are in accounts.py.
Email = Field(max_length=320)
Password = Field(max_length=1024)


class RegisterBody(BaseModel):
    email: str = Email
    username: str = Field(max_length=64)
    password: str = Password
    password_again: str = Password


class LoginBody(BaseModel):
    email: str = Email
    password: str = Password


class ForgotBody(BaseModel):
    email: str = Email


class ResetBody(BaseModel):
    token: str = Field(min_length=10, max_length=256)
    password: str = Password
    password_again: str = Password


class ChangePasswordBody(BaseModel):
    current_password: str = Password
    new_password: str = Password
    new_password_again: str = Password


class ChangeUsernameBody(BaseModel):
    current_password: str = Password
    username: str = Field(max_length=64)


class DeleteBody(BaseModel):
    password: str = Password


@router.get("/auth/config")
def auth_config() -> dict:
    """What the login page needs to know before the player types."""
    return {"password_reset_enabled": mailer.reset_enabled(), "rules": accounts.password_rules()}


@router.post("/auth/register", status_code=201)
def register(body: RegisterBody, request: Request, response: Response, db: Session = Depends(get_db)) -> dict:
    limits.take("register", limits.client_ip(request))
    user = accounts.register(db, body.email, body.username, body.password, body.password_again)
    security.start_session(db, response, user)
    return {"user": accounts.public_user(user)}


@router.post("/auth/login")
def login(body: LoginBody, request: Request, response: Response, db: Session = Depends(get_db)) -> dict:
    who = f"{limits.client_ip(request)}|{body.email.strip().lower()}"
    limits.check("login", who)  # before the password is even looked at
    try:
        user = accounts.login(db, body.email, body.password)
    except AccountError:
        limits.record_failure("login", who)
        raise
    limits.clear("login", who)
    security.start_session(db, response, user)
    return {"user": accounts.public_user(user)}


@router.post("/auth/refresh")
def refresh(request: Request, response: Response, db: Session = Depends(get_db)) -> dict:
    user, new_refresh = security.rotate_refresh_token(db, request.cookies.get(config.REFRESH_COOKIE, ""))
    security.set_session_cookies(response, security.make_access_token(user), new_refresh)
    return {"user": accounts.public_user(user)}


@router.post("/auth/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)) -> dict:
    """Works even with an expired access token: the cookies are always removed."""
    try:
        security.revoke_access(db, security.current_claims(request))
    except ApiError:
        pass
    security.revoke_refresh(db, request.cookies.get(config.REFRESH_COOKIE))
    security.clear_session_cookies(response)
    return {"ok": True}


@router.post("/auth/logout-all")
def logout_all(response: Response, user: User = Depends(security.current_player), db: Session = Depends(get_db)) -> dict:
    security.revoke_player(db, user.id)
    security.clear_session_cookies(response)
    return {"ok": True}


@router.post("/auth/forgot")
def forgot(body: ForgotBody, request: Request, background: BackgroundTasks, db: Session = Depends(get_db)) -> dict:
    if not mailer.reset_enabled():
        raise ApiError(503, "reset_off", "Password reset is off.")
    limits.take("forgot", f"{limits.client_ip(request)}|{body.email.strip().lower()}")
    # Mail is sent after the response so timing does not reveal whether the account exists.
    message = accounts.request_reset(db, body.email, send=lambda to, token: background.add_task(mailer.send_reset_email, to, token))
    return {"message": message}


@router.post("/auth/reset")
def reset(body: ResetBody, response: Response, db: Session = Depends(get_db)) -> dict:
    accounts.reset_password(db, body.token, body.password, body.password_again)
    security.clear_session_cookies(response)
    return {"ok": True, "message": "Password changed. Please sign in with your new password."}


@router.get("/me")
def me(user: User = Depends(security.current_player)) -> dict:
    return {"user": accounts.public_user(user)}


@router.post("/me/password")
def change_password(body: ChangePasswordBody, response: Response,
                    user: User = Depends(security.current_player), db: Session = Depends(get_db)) -> dict:
    limits.take("account", user.id)
    accounts.change_password(db, user, body.current_password, body.new_password, body.new_password_again)
    security.start_session(db, response, user)  # keep this device signed in with a fresh session
    return {"ok": True}


@router.post("/me/username")
def change_username(body: ChangeUsernameBody, user: User = Depends(security.current_player),
                    db: Session = Depends(get_db)) -> dict:
    limits.take("account", user.id)
    accounts.change_username(db, user, body.current_password, body.username)
    return {"user": accounts.public_user(user)}


@router.post("/me/delete")
def delete_me(body: DeleteBody, response: Response, user: User = Depends(security.current_player),
              db: Session = Depends(get_db)) -> dict:
    limits.take("account", user.id)
    accounts.delete_account(db, user, body.password)
    results.clear_cache()  # their rows are gone; drop them from cached boards now
    security.clear_session_cookies(response)
    return {"ok": True}
