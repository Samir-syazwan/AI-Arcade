"""Request ID, security headers and a same-origin check for every response."""
from __future__ import annotations

import ipaddress
import re
import time

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from gateway import config
from gateway.errors import error_body
from gateway.limits import client_ip
from shared.logs import REQUEST_ID, log_event, new_request_id

REQUEST_ID_PATTERN = re.compile(r"req_[A-Za-z0-9]{8,32}")
UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
SECURITY_HEADERS = {
    # Personal answers must never be cached by the browser or a proxy.
    "Cache-Control": "no-store",
    "Pragma": "no-cache",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Resource-Policy": "same-origin",
}


def log_ip(ip: str | None) -> str | None:
    """The network, not the player: IPv4 keeps /24, IPv6 keeps /48. A full IP is personal data and
    stays out of the logs; rate limiting still uses the full address in memory/Redis."""
    try:
        addr = ipaddress.ip_address((ip or "").strip())
    except ValueError:
        return None
    prefix = 24 if addr.version == 4 else 48
    return str(ipaddress.ip_network(f"{addr}/{prefix}", strict=False))


def install(app: FastAPI) -> None:
    @app.middleware("http")
    async def arcade_middleware(request: Request, call_next):
        # One request ID per click: reuse the one Nuxt sent (if well-formed), else make one.
        incoming = request.headers.get("x-request-id", "")
        rid = incoming if REQUEST_ID_PATTERN.fullmatch(incoming) else new_request_id()
        token = REQUEST_ID.set(rid)
        started = time.perf_counter()
        try:
            origin = request.headers.get("origin")
            if request.method in UNSAFE_METHODS and origin and origin.rstrip("/") not in config.allowed_origins():
                log_event("WARNING", "request_rejected", reason="bad_origin", path=request.url.path)
                response = JSONResponse(error_body("forbidden", "Request origin not allowed."), status_code=403)
            else:
                response = await call_next(request)
            for name, value in SECURITY_HEADERS.items():
                response.headers.setdefault(name, value)
            if config.cookie_secure():
                response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
            response.headers["X-Request-ID"] = rid
            player = getattr(request.state, "player", None)
            log_event("INFO", "request", rid, method=request.method, path=request.url.path,
                      status=response.status_code, latency_ms=round((time.perf_counter() - started) * 1000),
                      player=getattr(player, "game_id", None), net=log_ip(client_ip(request)))
            return response
        finally:
            REQUEST_ID.reset(token)
