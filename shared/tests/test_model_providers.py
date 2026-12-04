"""The arcade is model agnostic: any vendor is a settings change, resolved the same way for every game."""
from __future__ import annotations

import pytest

from shared import arcade
from shared import model_providers as MP


@pytest.mark.parametrize("provider, model, endpoint, expect_model", [
    ("openai", "gpt-4o-mini", "https://api.openai.com/v1", "gpt-4o-mini"),
    ("anthropic", "claude-haiku-5-5", "https://api.anthropic.com/v1", "claude-haiku-5-5"),
    ("gemini", "gemini/gemini-2.5-flash", "https://generativelanguage.googleapis.com/v1beta/openai", "gemini-2.5-flash"),
    ("groq", "llama-3.3-70b-versatile", "https://api.groq.com/openai/v1", "llama-3.3-70b-versatile"),
    ("openrouter", "openai/gpt-4o-mini", "https://openrouter.ai/api/v1", "openai/gpt-4o-mini"),  # keeps vendor/model
    ("ollama", "llama3.2", "http://localhost:11434/v1", "llama3.2"),
    ("google", "gemini-2.5-flash", "https://generativelanguage.googleapis.com/v1beta/openai", "gemini-2.5-flash"),
])
def test_each_vendor_resolves_to_its_openai_compatible_endpoint(provider, model, endpoint, expect_model):
    r = MP.resolve(provider, model, "", "k")
    assert r["LLM_BASE_URL"] == endpoint and r["LLM_MODEL"] == expect_model


def test_real_works_out_the_vendor():
    assert MP.resolve("real", "gpt-4o-mini")["LLM_PROVIDER"] == "openai"
    assert MP.resolve("real", "anthropic/claude-haiku-5-5")["LLM_PROVIDER"] == "anthropic"
    assert MP.resolve("real", "m", "https://api.groq.com/openai/v1/")["LLM_PROVIDER"] == "groq"
    assert MP.resolve("real", "m", "https://llm.example.com/v1")["LLM_PROVIDER"] == "compatible"


def test_base_url_overrides_and_must_be_safe():
    assert MP.resolve("openai", "m", "https://proxy.example.com/v1")["LLM_BASE_URL"] == "https://proxy.example.com/v1"
    with pytest.raises(MP.ProviderError, match="https://"):
        MP.resolve("compatible", "m", "http://evil.example.com/v1")
    with pytest.raises(MP.ProviderError, match="LLM_BASE_URL is required"):
        MP.resolve("compatible", "m")


def test_local_ollama_needs_no_key_but_cloud_does(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    monkeypatch.setenv("LLM_MODEL", "llama3.2")
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    assert arcade.llm_settings()["LLM_API_KEY"]  # placeholder the SDKs need
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    with pytest.raises(arcade.MissingSetting, match="LLM_API_KEY"):
        arcade.llm_settings()


def test_llm_settings_returns_the_resolved_model(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("LLM_MODEL", "gemini/gemini-2.5-flash")
    monkeypatch.setenv("LLM_API_KEY", "k-test")
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    s = arcade.llm_settings()
    assert s == {"LLM_PROVIDER": "gemini", "LLM_MODEL": "gemini-2.5-flash", "LLM_API_KEY": "k-test",
                 "LLM_BASE_URL": "https://generativelanguage.googleapis.com/v1beta/openai"}
