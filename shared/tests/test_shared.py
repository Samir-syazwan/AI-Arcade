import json

import pytest

from shared import arcade, fake_model, logs, recorder


def test_fake_model_answers_every_game(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "fake")
    assert arcade.is_fake()
    for game in ("mystery", "kitchen", "quiz"):
        assert fake_model.fake_reply(game)


def test_fake_structured_answers_are_json():
    for step in ("pantry", "recipe", "nutrition", "verdict"):
        json.loads(fake_model.fake_reply("kitchen", step))
    q = json.loads(fake_model.fake_reply("quiz", "question"))
    assert len(q["options"]) == 4 and 0 <= q["correct"] <= 3


@pytest.mark.parametrize("mode,exc", [("timeout", fake_model.ModelTimeout), ("error", fake_model.ModelError)])
def test_fake_failure_modes(mode, exc):
    fake_model.set_fake_mode(mode)
    try:
        with pytest.raises(exc):
            fake_model.fake_reply("quiz")
    finally:
        fake_model.set_fake_mode(None)


def test_fake_invalid_mode_returns_unparseable_text():
    fake_model.set_fake_mode("invalid")
    try:
        with pytest.raises(json.JSONDecodeError):
            json.loads(fake_model.fake_reply("kitchen", "recipe"))
    finally:
        fake_model.set_fake_mode(None)


def test_missing_required_setting_names_it(monkeypatch):
    monkeypatch.delenv("JWT_SECRET", raising=False)
    with pytest.raises(arcade.MissingSetting, match="JWT_SECRET"):
        arcade.setting("JWT_SECRET")


def test_real_provider_requires_key(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "real")
    monkeypatch.setenv("LLM_MODEL", "x/y")
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(arcade.MissingSetting, match="LLM_API_KEY"):
        arcade.llm_settings()


def test_bad_provider_refused(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "magic")
    with pytest.raises(arcade.MissingSetting, match="LLM_PROVIDER"):
        arcade.llm_settings()


def test_secrets_match_is_exact():
    assert arcade.secrets_match("a" * 40, "a" * 40)
    assert not arcade.secrets_match("a" * 39, "a" * 40)
    assert not arcade.secrets_match(None, "a" * 40)


def test_clean_fields_redacts_secrets_but_keeps_token_counts():
    out = logs.clean_fields({
        "password": "hunter2hunter2", "access_token": "abc", "api_key": "k", "input_tokens": 12,
        "note": "x" * 1000, "authorization": "Bearer z",
    })
    assert out["password"] == logs.REDACTED
    assert out["access_token"] == logs.REDACTED
    assert out["api_key"] == logs.REDACTED
    assert out["authorization"] == logs.REDACTED
    assert out["input_tokens"] == 12
    assert len(out["note"]) <= logs.MAX_FIELD_LENGTH + 1


def test_timed_model_call_records_and_logs():
    recorder.reset()
    result = logs.timed_model_call("quiz", "question", "req_test", lambda: fake_model.fake_call("quiz", "question", "p" * 40))
    assert result.model == fake_model.FAKE_MODEL_NAME
    [call] = recorder.snapshot()
    assert call["game"] == "quiz" and call["outcome"] == "ok" and call["request_id"] == "req_test"
    assert call["input_tokens"] == 10


def test_timed_model_call_records_timeouts():
    recorder.reset()
    fake_model.set_fake_mode("timeout")
    try:
        with pytest.raises(TimeoutError):
            logs.timed_model_call("quiz", "question", None, lambda: fake_model.fake_call("quiz"))
    finally:
        fake_model.set_fake_mode(None)
    assert recorder.snapshot()[0]["outcome"] == "timeout"
