"""Server-side rate limits: a sliding window per (rule, who).

* ``redis``  (Developer build): a sorted set per key, updated by one Lua script
  so every gateway worker shares the same count atomically.
* ``memory`` (Player build): the same algorithm in a dict. Correct only for a
  single gateway process; the README says so.

When a limit is hit the route answers 429 with a ``Retry-After`` header.
"""
from __future__ import annotations

import hashlib
import math
import threading
import time
import uuid
from datetime import datetime, timezone

from fastapi import Request

from gateway import config
from gateway.errors import ApiError
from shared.logs import log_event

# KEYS[1]=key ARGV: now_ms, window_ms, limit, member, commit(1/0)
# Returns {allowed(1/0), retry_after_ms, count}
SLIDING_WINDOW_LUA = """
local key = KEYS[1]
local now = tonumber(ARGV[1])
local window = tonumber(ARGV[2])
local limit = tonumber(ARGV[3])
redis.call('ZREMRANGEBYSCORE', key, 0, now - window)
local count = redis.call('ZCARD', key)
if count >= limit then
  local oldest = redis.call('ZRANGE', key, 0, 0, 'WITHSCORES')
  local retry = window
  if oldest[2] then retry = tonumber(oldest[2]) + window - now end
  return {0, retry, count}
end
if ARGV[5] == '1' then
  redis.call('ZADD', key, now, ARGV[4])
  redis.call('PEXPIRE', key, window)
  count = count + 1
end
return {1, 0, count}
"""


class MemoryBackend:
    def __init__(self) -> None:
        self._hits: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def hit(self, key: str, limit: int, window: int, commit: bool = True) -> tuple[bool, int]:
        now = time.time()
        with self._lock:
            hits = [t for t in self._hits.get(key, []) if t > now - window]
            if len(hits) >= limit:
                self._hits[key] = hits
                return False, max(1, math.ceil(hits[0] + window - now))
            if commit:
                hits.append(now)
            self._hits[key] = hits
            return True, 0

    def clear(self, key: str) -> None:
        with self._lock:
            self._hits.pop(key, None)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


def redis_hint(exc: Exception) -> str:
    """A short, secret-free hint for the log about why Redis refused us."""
    name = type(exc).__name__
    text = str(exc)
    if name == "AuthenticationError" or "NOAUTH" in text or "AUTH" in text:
        return ("Redis asked for a password. REDIS_URL probably points at another program's Redis "
                "(for example a Langfuse stack on port 6379): use the arcade's own Redis, or RATE_LIMIT_BACKEND=memory")
    if name in {"ConnectionError", "TimeoutError"}:
        return "Redis is not reachable at REDIS_URL: start it, or use RATE_LIMIT_BACKEND=memory for one local gateway"
    return "Redis returned an error"


def _unavailable(exc: Exception) -> ApiError:
    # Fail closed: without a working limit store no limited action is allowed through.
    log_event("ERROR", "rate_limit_backend_error", error=type(exc).__name__, hint=redis_hint(exc))
    return ApiError(503, "limits_unavailable",
                    "The arcade cannot check its safety limits right now, so nothing was done. Try again in a minute.")


class RedisBackend:
    def __init__(self, client) -> None:
        import redis

        self.client = client
        self._errors = redis.RedisError
        self._script = client.register_script(SLIDING_WINDOW_LUA)

    def hit(self, key: str, limit: int, window: int, commit: bool = True) -> tuple[bool, int]:
        now_ms = int(time.time() * 1000)
        try:
            allowed, retry_ms, _ = self._script(
                keys=[key], args=[now_ms, window * 1000, limit, f"{now_ms}-{uuid.uuid4().hex}", "1" if commit else "0"]
            )
        except self._errors as exc:
            raise _unavailable(exc) from exc
        return bool(int(allowed)), max(1, math.ceil(int(retry_ms) / 1000)) if not int(allowed) else 0

    def clear(self, key: str) -> None:
        try:
            self.client.delete(key)
        except self._errors as exc:
            raise _unavailable(exc) from exc

    def reset(self) -> None:
        for key in self.client.scan_iter("rl:*"):
            self.client.delete(key)

    def ping(self) -> str | None:
        """None when Redis answers, else a hint for the start-up log."""
        try:
            self.client.ping()
            return None
        except self._errors as exc:
            return f"{type(exc).__name__}: {redis_hint(exc)}"


_backend: MemoryBackend | RedisBackend | None = None


def get_backend() -> MemoryBackend | RedisBackend:
    global _backend
    if _backend is None:
        if config.rate_limit_backend() == "redis":
            import redis

            _backend = RedisBackend(redis.Redis.from_url(config.redis_url(), decode_responses=True))
        else:
            _backend = MemoryBackend()
    return _backend


def set_backend(backend: MemoryBackend | RedisBackend | None) -> None:
    """Tests swap in a fresh backend."""
    global _backend
    _backend = backend


def _key(rule: str, who: str) -> str:
    # Hash the identity so emails and IPs are not stored in Redis in plain text.
    digest = hashlib.sha256(who.lower().encode()).hexdigest()[:32]
    return f"rl:{rule}:{digest}"


def _too_many(rule: str, retry_after: int) -> ApiError:
    log_event("WARNING", "rate_limited", rule=rule, retry_after=retry_after)
    return ApiError(429, "rate_limited", f"Too many attempts. Try again in {retry_after} seconds.",
                    headers={"Retry-After": str(retry_after)})


def take(rule: str, who: str) -> None:
    """Count one use of ``rule`` by ``who``; raise 429 if over the limit."""
    limit, window = config.LIMITS[rule]
    allowed, retry = get_backend().hit(_key(rule, who), limit, window)
    if not allowed:
        raise _too_many(rule, retry)


def check(rule: str, who: str) -> None:
    """Raise 429 if already over the limit, without counting (used before a login)."""
    limit, window = config.LIMITS[rule]
    allowed, retry = get_backend().hit(_key(rule, who), limit, window, commit=False)
    if not allowed:
        raise _too_many(rule, retry)


def record_failure(rule: str, who: str) -> None:
    """Count a failure (wrong password) without raising."""
    limit, window = config.LIMITS[rule]
    get_backend().hit(_key(rule, who), limit, window)


def clear(rule: str, who: str) -> None:
    get_backend().clear(_key(rule, who))


def take_daily_model_action(player_id: str) -> None:
    """Daily model budget per player, reset at midnight UTC."""
    now = datetime.now(timezone.utc)
    seconds_left = 86400 - (now.hour * 3600 + now.minute * 60 + now.second)
    key = _key(f"daily:{now:%Y%m%d}", player_id)
    allowed, _ = get_backend().hit(key, config.DAILY_MODEL_ACTIONS, 86400)
    if not allowed:
        log_event("WARNING", "daily_budget_exhausted", player=player_id)
        raise ApiError(429, "daily_budget",
                       "You have used today's AI budget. Come back tomorrow.",
                       headers={"Retry-After": str(max(1, seconds_left))})


def client_ip(request: Request) -> str:
    """The connecting IP. ``X-Forwarded-For`` is trusted only from our own proxy."""
    peer = request.client.host if request.client else "unknown"
    if peer in config.trusted_proxies():
        forwarded = request.headers.get("x-forwarded-for", "")
        # The right-most entry was added by our proxy; earlier ones are client-controlled.
        parts = [p.strip() for p in forwarded.split(",") if p.strip()]
        if parts:
            return parts[-1]
    return peer
