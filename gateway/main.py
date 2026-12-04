"""The gateway: the only public entry point behind Nuxt.

Run from the repository root:
    uvicorn gateway.main:app --host 127.0.0.1 --port 8300
"""
from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI

from gateway import auth_routes, config, db, errors, game_routes, limits, middleware
from shared import logs


@asynccontextmanager
async def lifespan(_: FastAPI):
    config.jwt_secret()  # stop at start-up, naming the setting, if it is missing
    db.init_engine()
    logs.log_event("INFO", "service_started", backend=config.rate_limit_backend())
    backend = limits.get_backend()
    if isinstance(backend, limits.RedisBackend) and (problem := backend.ping()):
        # Not fatal (Redis may start later), but say so now instead of failing on the first click.
        logs.log_event("ERROR", "rate_limit_backend_unreachable", detail=problem)
    yield


def create_app() -> FastAPI:
    logs.configure("gateway")
    app = FastAPI(title="AI Arcade gateway", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    errors.install(app)
    middleware.install(app)
    app.include_router(auth_routes.router)
    app.include_router(game_routes.router)

    @app.get("/api/health")
    def health() -> dict:
        return {"ok": True, "service": "gateway"}

    return app


app = create_app()
