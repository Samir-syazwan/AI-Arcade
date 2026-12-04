"""Test settings: in-memory SQLite, in-memory mail and limiter, synthetic secrets."""
import os

# Must be set before the gateway modules are imported.
os.environ.update({
    "APP_ENV": "test",
    "DATABASE_URL": "sqlite://",
    "JWT_SECRET": "test-only-jwt-secret-0123456789abcdef0123456789",
    "INTERNAL_SECRET": "test-only-internal-secret-0123456789abcdef",
    "MAIL_BACKEND": "memory",
    "RATE_LIMIT_BACKEND": "memory",
    "COOKIE_SECURE": "false",
    "LLM_PROVIDER": "fake",
    "TRUSTED_PROXIES": "",
})

import pytest
from fastapi.testclient import TestClient

from gateway import limits, mailer
from gateway.main import app

PASSWORD = "Correct-Horse-42"


@pytest.fixture
def client():
    limits.set_backend(limits.MemoryBackend())
    mailer.OUTBOX.clear()
    with TestClient(app) as c:
        yield c
    limits.set_backend(None)


def register(client, email="ada@example.com", username="ada_l", password=PASSWORD, again=None):
    return client.post("/api/auth/register", json={
        "email": email, "username": username, "password": password,
        "password_again": password if again is None else again,
    })


def login(client, email="ada@example.com", password=PASSWORD):
    return client.post("/api/auth/login", json={"email": email, "password": password})


@pytest.fixture
def signed_in(client):
    assert register(client).status_code == 201
    return client
