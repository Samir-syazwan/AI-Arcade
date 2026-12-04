"""Real-model adapter: models that refuse a custom temperature or JSON mode still work (no network here)."""
from __future__ import annotations

import asyncio
import types

import httpx
import openai
import pytest

from quiz import llm


class FakeClient:
    """Stands in for openai.AsyncOpenAI: refuses `temperature` with HTTP 400 like newer reasoning models."""

    calls: list[dict] = []

    def __init__(self, **_):
        self.chat = types.SimpleNamespace(completions=types.SimpleNamespace(create=self.create))

    async def create(self, **kwargs):
        FakeClient.calls.append(kwargs)
        if "temperature" in kwargs:
            resp = httpx.Response(400, request=httpx.Request("POST", "https://api.example.com/v1/chat/completions"))
            raise openai.BadRequestError("Unsupported value: 'temperature' does not support 0.9 with this model.",
                                         response=resp, body=None)
        msg = types.SimpleNamespace(content='{"choice": 1}')
        return types.SimpleNamespace(choices=[types.SimpleNamespace(message=msg)],
                                     usage=types.SimpleNamespace(prompt_tokens=10, completion_tokens=3))


@pytest.fixture
def real_model(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "real")
    monkeypatch.setenv("LLM_MODEL", "test-model")
    monkeypatch.setenv("LLM_API_KEY", "sk-test-not-real")
    monkeypatch.setattr(openai, "AsyncOpenAI", FakeClient)
    monkeypatch.setattr(llm, "_UNSUPPORTED", set())
    FakeClient.calls = []


def test_refused_temperature_is_dropped_and_remembered(real_model):
    model = llm.ArcadeLlm(model="test-model", step="answer", persona="joker")
    out = asyncio.run(model._real("system", "user", 0.9, True))
    assert out.text == '{"choice": 1}' and out.input_tokens == 10
    assert "temperature" in FakeClient.calls[0] and "temperature" not in FakeClient.calls[1]
    assert FakeClient.calls[1]["response_format"] == {"type": "json_object"}  # only the refused setting goes
    asyncio.run(model._real("system", "user", 0.5, False))
    assert "temperature" not in FakeClient.calls[2]  # not sent again in this process
    assert len(FakeClient.calls) == 3


def test_other_bad_requests_still_fail(real_model, monkeypatch):
    async def always_400(self, **kwargs):
        FakeClient.calls.append(kwargs)
        resp = httpx.Response(400, request=httpx.Request("POST", "https://api.example.com/v1/chat/completions"))
        raise openai.BadRequestError("The model 'test-model' does not exist.", response=resp, body=None)

    monkeypatch.setattr(FakeClient, "create", always_400)
    model = llm.ArcadeLlm(model="test-model", step="question")
    with pytest.raises(llm.ModelError):
        asyncio.run(model._real("system", "user", 0.9, True))
    assert len(FakeClient.calls) == 1  # nothing to drop: no blind retry
