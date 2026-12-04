"""Gateway dials. Change values and test the effect; keep the names."""
from __future__ import annotations

import re
from pathlib import Path

from shared.arcade import flag, number, setting

HERE = Path(__file__).resolve().parent

# ---------- accounts ----------
MIN_PASSWORD = 10
MAX_PASSWORD = 256
USERNAME_PATTERN = re.compile(r"[A-Za-z0-9_]{3,20}")
RESERVED_USERNAMES = {
    "admin", "administrator", "root", "system", "support", "moderator", "mod", "staff",
    "arcade", "gateway", "official", "security", "null", "undefined", "anonymous", "owner",
    "help", "info", "api", "me", "you", "guest", "test", "superuser", "sysadmin", "webmaster",
}
# Matched as substrings of the lowercased username (with _ removed). Extend as needed.
OFFENSIVE_WORDS = {
    "fuck", "shit", "bitch", "cunt", "dick", "cock", "pussy", "whore", "slut", "bastard",
    "nazi", "hitler", "rape", "porn", "asshole", "wank", "twat",
}
COMMON_PASSWORDS = {
    line.strip().lower()
    for line in (HERE / "common_passwords.txt").read_text(encoding="utf-8").splitlines()
    if line.strip() and not line.startswith("#")
}
RESET_MINUTES = 30
SITE_URL = setting("SITE_URL", "http://localhost:3100").rstrip("/")
GAME_ID_PREFIX = "AA-"

# ---------- tokens (Stage 3) ----------
ACCESS_MINUTES = 15
REFRESH_DAYS = 7
JWT_ALGORITHM = "HS256"
ACCESS_COOKIE = "arcade_access"
REFRESH_COOKIE = "arcade_refresh"
COOKIE_SAMESITE = "lax"


def cookie_secure() -> bool:
    return flag("COOKIE_SECURE", False)


def jwt_secret() -> str:
    secret = setting("JWT_SECRET")
    if len(secret.encode()) < 32:
        raise RuntimeError("JWT_SECRET must be at least 32 bytes.")
    return secret


# ---------- rate limits (Stage 3) ----------
# rule: (limit, window seconds)
LIMITS: dict[str, tuple[int, int]] = {
    "login": (5, 900),          # failed sign-ins, key = IP + email
    "register": (10, 3600),     # key = IP
    "forgot": (3, 3600),        # key = IP + email
    "action": (30, 60),         # key = player ID
    "new_game": (10, 3600),     # key = player ID
    "leaderboard": (60, 60),    # key = player ID
    "account": (10, 900),       # change password/username/delete, key = player ID
    "poll": (120, 60),          # reading game state (kitchen polls its job), key = player ID
}
DAILY_MODEL_ACTIONS = int(number("DAILY_MODEL_ACTIONS", 300))


def rate_limit_backend() -> str:
    return setting("RATE_LIMIT_BACKEND", "memory").lower()


def redis_url() -> str:
    return setting("REDIS_URL", "redis://localhost:6379/0")


def trusted_proxies() -> set[str]:
    return {p.strip() for p in setting("TRUSTED_PROXIES", "").split(",") if p.strip()}


def allowed_origins() -> set[str]:
    raw = setting("ALLOWED_ORIGINS", "https://localhost:3100,http://localhost:3100")
    return {o.strip().rstrip("/") for o in raw.split(",") if o.strip()}


def database_url() -> str:
    return setting("DATABASE_URL", "sqlite:///./data/arcade.db")


# ---------- game services (Stage 7) ----------
GAMES = ("mystery", "kitchen", "quiz")
TIMEOUT_SECONDS = 60
LEADERBOARD_CACHE_SECONDS = 30
LEADERBOARD_SIZE = 10
MAX_BODY_BYTES = 16 * 1024  # largest request body forwarded to a game service

# What a game service may report. Anything else is ignored and logged, never recorded.
OUTCOMES = {"mystery": {"won", "lost"}, "kitchen": {"served", "refused"}, "quiz": {"finished"}}
MAX_POINTS = {"mystery": 1, "kitchen": 10, "quiz": 50}
MAX_EFFORT = 1000
_DEFAULT_URLS = {"mystery": "http://127.0.0.1:8301", "kitchen": "http://127.0.0.1:8302",
                 "quiz": "http://127.0.0.1:8303"}


def service_url(game: str) -> str:
    """Internal address of a game service (MYSTERY_URL, KITCHEN_URL, QUIZ_URL)."""
    return setting(f"{game.upper()}_URL", _DEFAULT_URLS[game]).rstrip("/")
