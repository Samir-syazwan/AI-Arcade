"""Sessions: signed access tokens, rotating refresh tokens, revocation.

Code owns identity and session validity.

* Access token: JWT (HS256), 15 minutes, claims sub/iat/exp/jti/role/ver.
  No email, password or key inside: anyone can decode the payload.
* Refresh token: opaque random string, 7 days, only its hash is stored.
  Rotated on every use; replaying a used one revokes its whole family.
* Revocation: per-player ``token_version`` (sign out everywhere, password
  reset/change) plus a revoked-``jti`` list (single sign-out).
* Both live in HttpOnly, SameSite cookies (Secure when served over HTTPS),
  never in localStorage.
"""
from __future__ import annotations

import secrets
import uuid
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, Request, Response
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from gateway import config
from gateway.db import RefreshToken, RevokedToken, User, get_db, utcnow
from gateway.errors import ApiError
from shared.logs import log_event

SIGN_IN_AGAIN = "Please sign in again."
REQUIRED_CLAIMS = ["sub", "iat", "exp", "jti", "role", "ver"]


def _unauthorized(reason: str) -> ApiError:
    log_event("INFO", "token_rejected", reason=reason)
    return ApiError(401, "not_signed_in", SIGN_IN_AGAIN)


def _hash(token: str) -> str:
    from gateway.accounts import hash_token

    return hash_token(token)


# ---------------------------------------------------------------------------
# Access tokens
# ---------------------------------------------------------------------------
def make_access_token(user: User) -> str:
    now = datetime.now(timezone.utc)
    claims = {
        "sub": user.id,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=config.ACCESS_MINUTES)).timestamp()),
        "jti": uuid.uuid4().hex,
        "role": user.role,
        "ver": user.token_version,
    }
    return jwt.encode(claims, config.jwt_secret(), algorithm=config.JWT_ALGORITHM)


def read_token(token: str) -> dict:
    """Verify signature, expiry, required claims and the one allowed algorithm."""
    if not token:
        raise _unauthorized("missing")
    try:
        return jwt.decode(
            token,
            config.jwt_secret(),
            algorithms=[config.JWT_ALGORITHM],  # never "none", never another algorithm
            options={"require": REQUIRED_CLAIMS},
        )
    except jwt.ExpiredSignatureError:
        raise _unauthorized("expired")
    except jwt.InvalidTokenError:
        raise _unauthorized("invalid")


# ---------------------------------------------------------------------------
# Refresh tokens
# ---------------------------------------------------------------------------
def make_refresh_token(db: Session, user: User, family: str | None = None) -> str:
    raw = secrets.token_urlsafe(32)
    db.add(RefreshToken(
        token_hash=_hash(raw),
        user_id=user.id,
        family_id=family or str(uuid.uuid4()),
        token_version=user.token_version,
        expires_at=utcnow() + timedelta(days=config.REFRESH_DAYS),
    ))
    db.commit()
    return raw


def _revoke_family(db: Session, family_id: str) -> None:
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    )
    db.commit()


def rotate_refresh_token(db: Session, token: str) -> tuple[User, str]:
    """Use a refresh token once and get a new one in the same family."""
    row = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == _hash(token or "")))
    if row is None:
        raise _unauthorized("refresh_unknown")
    if row.used_at is not None or row.revoked_at is not None:
        # A used token came back: it was stolen or replayed. Kill the family.
        _revoke_family(db, row.family_id)
        log_event("WARNING", "refresh_reuse_detected", family=row.family_id[:8])
        raise _unauthorized("refresh_reused")
    if row.expires_at <= utcnow():
        raise _unauthorized("refresh_expired")
    user = db.get(User, row.user_id)
    if user is None or user.token_version != row.token_version:
        raise _unauthorized("refresh_revoked")
    row.used_at = utcnow()
    db.commit()
    return user, make_refresh_token(db, user, family=row.family_id)


def revoke_refresh(db: Session, token: str | None) -> None:
    """Sign-out: end this device's refresh family."""
    if not token:
        return
    row = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == _hash(token)))
    if row is not None:
        _revoke_family(db, row.family_id)


# ---------------------------------------------------------------------------
# Revocation
# ---------------------------------------------------------------------------
def revoke_player(db: Session, user_id: str) -> None:
    """Every access and refresh token the player holds stops working."""
    user = db.get(User, user_id)
    if user is None:
        return
    user.token_version += 1
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    )
    db.commit()


def revoke_access(db: Session, claims: dict) -> None:
    """Keep this jti on the revoked list until the token would have expired anyway."""
    expires = datetime.fromtimestamp(int(claims["exp"]), tz=timezone.utc).replace(tzinfo=None)
    if db.get(RevokedToken, claims["jti"]) is None:
        db.add(RevokedToken(jti=claims["jti"], expires_at=expires))
    db.execute(delete(RevokedToken).where(RevokedToken.expires_at < utcnow()))
    db.commit()


# ---------------------------------------------------------------------------
# Cookies
# ---------------------------------------------------------------------------
def set_session_cookies(response: Response, access: str, refresh: str) -> None:
    common = {"httponly": True, "secure": config.cookie_secure(), "samesite": config.COOKIE_SAMESITE, "path": "/"}
    response.set_cookie(config.ACCESS_COOKIE, access, max_age=config.ACCESS_MINUTES * 60, **common)
    response.set_cookie(config.REFRESH_COOKIE, refresh, max_age=config.REFRESH_DAYS * 86400, **common)


def clear_session_cookies(response: Response) -> None:
    for name in (config.ACCESS_COOKIE, config.REFRESH_COOKIE):
        response.delete_cookie(name, path="/", httponly=True, secure=config.cookie_secure(),
                               samesite=config.COOKIE_SAMESITE)


def start_session(db: Session, response: Response, user: User) -> None:
    set_session_cookies(response, make_access_token(user), make_refresh_token(db, user))


# ---------------------------------------------------------------------------
# Dependency for every protected route
# ---------------------------------------------------------------------------
def current_claims(request: Request) -> dict:
    return read_token(request.cookies.get(config.ACCESS_COOKIE, ""))


def current_player(request: Request, db: Session = Depends(get_db)) -> User:
    """Signature, expiry, not revoked, player still exists, token version matches."""
    claims = current_claims(request)
    if db.get(RevokedToken, claims["jti"]) is not None:
        raise _unauthorized("revoked")
    user = db.get(User, claims["sub"])
    if user is None:
        raise _unauthorized("no_player")
    if user.token_version != claims["ver"]:
        raise _unauthorized("old_version")
    request.state.player = user
    request.state.claims = claims
    return user
