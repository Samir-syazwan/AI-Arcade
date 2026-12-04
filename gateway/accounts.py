"""Account rules. Code owns every validation rule and account-security decision.

The browser shows a live "meets the rules" tick for comfort only; every rule
is checked again here.
"""
from __future__ import annotations

import hashlib
import secrets
from datetime import timedelta
from typing import Callable

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from email_validator import EmailNotValidError, validate_email
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from gateway import config, security
from gateway.db import ResetToken, User, utcnow
from shared.logs import log_event

# Argon2id with a fresh random salt per hash; verification is constant time.
HASHER = PasswordHasher()
# Verified when the email is unknown so both paths cost the same time.
DUMMY_HASH = HASHER.hash("dummy-password-for-timing-only")

LOGIN_FAILED = "Email or password is wrong."
RESET_SENT = "If that email has an account, a link is on its way."
TAKEN = "That email or username is taken."
BAD_RESET = "This reset link is invalid or has expired. Ask for a new one."


class AccountError(Exception):
    def __init__(self, message: str, status: int = 400, code: str = "invalid"):
        super().__init__(message)
        self.message = message
        self.status = status
        self.code = code


def hash_token(token: str) -> str:
    """Reset/refresh tokens are 256-bit random values, so SHA-256 is enough."""
    return hashlib.sha256(token.encode()).hexdigest()


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------
def clean_email(email: str) -> str:
    """Trim, validate with a library, normalise and lowercase."""
    try:
        info = validate_email((email or "").strip(), check_deliverability=False)
    except EmailNotValidError as exc:
        raise AccountError("Enter a valid email address.", 422, "bad_email") from exc
    return info.normalized.lower()


def check_username(username: str) -> str:
    name = (username or "").strip()
    if not config.USERNAME_PATTERN.fullmatch(name):
        raise AccountError("Username must be 3 to 20 letters, numbers or underscores.", 422, "bad_username")
    low = name.lower()
    squashed = low.replace("_", "")
    if low in config.RESERVED_USERNAMES or squashed in config.RESERVED_USERNAMES:
        raise AccountError("That username is reserved. Pick another.", 422, "bad_username")
    if any(word in squashed for word in config.OFFENSIVE_WORDS):
        raise AccountError("That username is not allowed. Pick another.", 422, "bad_username")
    return name


def check_password(password: str, email: str, username: str) -> None:
    password = password or ""
    if len(password) < config.MIN_PASSWORD:
        raise AccountError(f"Password must be at least {config.MIN_PASSWORD} characters.", 422, "weak_password")
    if len(password) > config.MAX_PASSWORD:
        raise AccountError(f"Password must be at most {config.MAX_PASSWORD} characters.", 422, "weak_password")
    low = password.lower()
    if low in config.COMMON_PASSWORDS:
        raise AccountError("That password is too common. Choose something harder to guess.", 422, "weak_password")
    email_low = (email or "").lower()
    if low in {email_low, email_low.split("@")[0], (username or "").lower()}:
        raise AccountError("Password must not be the same as your email or username.", 422, "weak_password")


def password_rules() -> dict:
    """Shown on the page before the player types."""
    return {
        "min_length": config.MIN_PASSWORD,
        "max_length": config.MAX_PASSWORD,
        "not_email_or_username": True,
        "not_common": True,
        "username_pattern": config.USERNAME_PATTERN.pattern,
    }


def _verify(hash_: str, password: str) -> bool:
    try:
        return HASHER.verify(hash_, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def _require_current_password(user: User, password: str) -> None:
    if not _verify(user.password_hash, password or ""):
        raise AccountError("Your current password is wrong.", 403, "wrong_password")


def _find_by_email(db: Session, email: str) -> User | None:
    return db.scalar(select(User).where(func.lower(User.email) == email.lower()))


# ---------------------------------------------------------------------------
# Register / sign in
# ---------------------------------------------------------------------------
def register(db: Session, email: str, username: str, password: str, again: str) -> User:
    email = clean_email(email)
    username = check_username(username)
    check_password(password, email, username)
    if password != again:
        raise AccountError("The two passwords do not match.", 422, "password_mismatch")
    user = User(email=email, username=username, password_hash=HASHER.hash(password))
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise AccountError(TAKEN, 409, "taken") from exc
    db.refresh(user)
    log_event("INFO", "account_created", player=user.game_id)
    return user


def login(db: Session, email: str, password: str) -> User:
    """Same message and roughly the same time for unknown email and wrong password."""
    try:
        email = clean_email(email)
    except AccountError:
        email = ""
    user = _find_by_email(db, email) if email else None
    if user is None:
        _verify(DUMMY_HASH, password or "")
        raise AccountError(LOGIN_FAILED, 401, "login_failed")
    if not _verify(user.password_hash, password or ""):
        raise AccountError(LOGIN_FAILED, 401, "login_failed")
    if HASHER.check_needs_rehash(user.password_hash):
        user.password_hash = HASHER.hash(password)
        db.commit()
    return user


# ---------------------------------------------------------------------------
# Forgot / reset password
# ---------------------------------------------------------------------------
def request_reset(db: Session, email: str, send: Callable[[str, str], None] | None = None) -> str:
    """Always returns the same public message.

    ``send(email, token)`` delivers the link; the route runs it in the
    background so the response time does not reveal whether the email exists.
    """
    from gateway import mailer

    send = send or mailer.send_reset_email
    try:
        email = clean_email(email)
    except AccountError:
        return RESET_SENT
    user = _find_by_email(db, email)
    if user is None:
        return RESET_SENT
    token = secrets.token_urlsafe(32)
    db.add(ResetToken(
        token_hash=hash_token(token),
        user_id=user.id,
        expires_at=utcnow() + timedelta(minutes=config.RESET_MINUTES),
    ))
    db.commit()
    send(user.email, token)
    return RESET_SENT


def reset_password(db: Session, token: str, new_password: str, again: str | None = None) -> User:
    row = db.scalar(select(ResetToken).where(ResetToken.token_hash == hash_token(token or "")))
    if row is None or row.used_at is not None or row.expires_at <= utcnow():
        raise AccountError(BAD_RESET, 400, "bad_reset_token")
    user = db.get(User, row.user_id)
    if user is None:
        raise AccountError(BAD_RESET, 400, "bad_reset_token")
    check_password(new_password, user.email, user.username)
    if again is not None and new_password != again:
        raise AccountError("The two passwords do not match.", 422, "password_mismatch")
    now = utcnow()
    user.password_hash = HASHER.hash(new_password)
    # Use this token and every other open reset token for the player.
    for other in db.scalars(select(ResetToken).where(ResetToken.user_id == user.id, ResetToken.used_at.is_(None))):
        other.used_at = now
    db.commit()
    security.revoke_player(db, user.id)  # every existing session ends
    log_event("INFO", "password_reset", player=user.game_id)
    return user


# ---------------------------------------------------------------------------
# Changes that need the current password
# ---------------------------------------------------------------------------
def change_password(db: Session, user: User, current: str, new_password: str, again: str) -> User:
    _require_current_password(user, current)
    check_password(new_password, user.email, user.username)
    if new_password != again:
        raise AccountError("The two passwords do not match.", 422, "password_mismatch")
    user.password_hash = HASHER.hash(new_password)
    db.commit()
    security.revoke_player(db, user.id)  # other devices are signed out
    log_event("INFO", "password_changed", player=user.game_id)
    return user


def change_username(db: Session, user: User, current: str, new_username: str) -> User:
    _require_current_password(user, current)
    name = check_username(new_username)
    if (user.password_hash and _verify(user.password_hash, name)) or name.lower() == user.email.lower():
        raise AccountError("Username must not be the same as your password or email.", 422, "bad_username")
    user.username = name
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise AccountError(TAKEN, 409, "taken") from exc
    log_event("INFO", "username_changed", player=user.game_id)
    return user


def delete_account(db: Session, user: User, password: str) -> None:
    """Removes the player, their tokens and their results (every leaderboard)."""
    _require_current_password(user, password)
    game_id = user.game_id
    db.delete(user)
    db.commit()
    log_event("INFO", "account_deleted", player=game_id)


def public_user(user: User) -> dict:
    """The only user fields any route returns. Never the hash."""
    return {
        "id": user.id,
        "email": user.email,
        "username": user.username,
        "game_id": user.game_id,
        "role": user.role,
        "created_at": user.created_at.isoformat() + "Z",
    }
