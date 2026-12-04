"""Phase 14: log fields, never-log rules, safety events in the log, retention, monitoring alerts."""
from __future__ import annotations

import importlib.util
import json
import logging
import os
import time
from pathlib import Path

import pytest

from harness import guard
from shared import fake_model, logs, recorder

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def captured():
    """Every JSON line the event logger writes during the test."""
    lines: list[dict] = []

    class Grab(logging.Handler):
        def emit(self, record):
            lines.append(json.loads(record.getMessage()))

    h = Grab()
    logs._logger.addHandler(h)
    old = logs._logger.level
    logs._logger.setLevel(logging.DEBUG)
    yield lines
    logs._logger.removeHandler(h)
    logs._logger.setLevel(old)


def test_model_call_line_has_every_production_field(captured):
    recorder.reset()
    budget = guard.Budget(max_calls=5, max_tokens=10_000, max_cost=1.0)
    with guard.scope("quiz", "game123:r1", budget, "TQ-AB12CD34"):
        logs.timed_model_call("quiz", "question", "req_abcdef0123456789",
                              lambda: fake_model.fake_call("quiz", "question", "p" * 40), player_id="TQ-AB12CD34")
    [line] = [e for e in captured if e["event"] == "model_call"]
    for key in ("time", "service", "level", "request_id", "player_id", "game", "game_id", "step", "event",
                "model", "input_tokens", "output_tokens", "latency_ms", "cost", "outcome"):
        assert key in line, key
    assert line["request_id"] == "req_abcdef0123456789"
    assert line["game_id"] == "game123:r1" and line["player_id"] == "TQ-AB12CD34"
    assert line["time"].endswith("Z") and line["outcome"] == "ok"


def test_player_field_is_always_called_player_id(captured):
    entry = logs.log_event("INFO", "game_created", game="mystery", player="TQ-AB12CD34")
    assert entry["player_id"] == "TQ-AB12CD34" and "player" not in entry


def test_never_logged_values_are_redacted(captured):
    entry = logs.log_event("INFO", "probe", password="hunter2hunter2", password_hash="$argon2id$...",
                           session_token="eyJabc", access_token="eyJdef", api_key="sk-live", internal_secret="s3cr3t",
                           authorization="Bearer x", cookie="arcade_session=1", prompt="You are a suspect...",
                           solution="s3", killer="s3", answer_key=2)
    text = json.dumps(captured[-1])
    for secret in ["hunter2", "argon2id", "eyJabc", "eyJdef", "sk-live", "s3cr3t", "Bearer", "arcade_session",
                   "You are a suspect", '"s3"']:
        assert secret not in text, secret
    assert entry["event"] == "probe" and entry["password"] == logs.REDACTED


def test_safety_trace_events_also_reach_the_log(captured):
    trace = guard.Trace("mystery", "g42", "TQ-AB12CD34")
    trace.add("output_replaced", step="suspect", reason="solved_claim", text="The killer is s3")
    trace.add("action", step="interrogate", length=12)  # ordinary step: trace only
    trace.add("decision", attempt=1, decision="refuse", allergy_hits=["egg"])
    events = [e["event"] for e in captured]
    assert "output_replaced" in events and "decision" in events and "action" not in events
    line = next(e for e in captured if e["event"] == "output_replaced")
    assert line["level"] == "WARNING" and line["game_id"] == "g42" and line["reason"] == "solved_claim"
    assert "killer" not in json.dumps(line).lower()  # the reply text is dropped by the trace, so never logged


def test_old_trace_files_are_pruned(tmp_path):
    old, new = tmp_path / "quiz" / "old.jsonl", tmp_path / "quiz" / "new.jsonl"
    old.parent.mkdir()
    old.write_text("{}\n")
    new.write_text("{}\n")
    ten_days_ago = time.time() - 10 * 86400
    os.utime(old, (ten_days_ago, ten_days_ago))
    assert guard.prune_traces(7, tmp_path) == 1
    assert not old.exists() and new.exists()


def test_retention_days_setting(monkeypatch):
    monkeypatch.setenv("LOG_RETENTION_DAYS", "14")
    assert logs.retention_days("LOG_RETENTION_DAYS") == 14
    monkeypatch.setenv("LOG_RETENTION_DAYS", "zero")
    assert logs.retention_days("LOG_RETENTION_DAYS") == 7


def test_gateway_logs_the_network_not_the_ip():
    from gateway.middleware import log_ip

    assert log_ip("203.0.113.77") == "203.0.113.0/24"
    assert log_ip("2001:db8:1234:5678::1") == "2001:db8:1234::/48"
    assert log_ip("not-an-ip") is None


# ---------------------------------------------------------------------------
# Monitoring
# ---------------------------------------------------------------------------
def load_monitor():
    spec = importlib.util.spec_from_file_location("monitor", ROOT / "scripts" / "monitor.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def write_log(folder: Path, name: str, entries: list[dict]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    now = "2026-12-04T10:00:00.000Z"
    with (folder / name).open("w", encoding="utf-8") as fh:
        for e in entries:
            fh.write(json.dumps({"time": now, "level": "INFO", "request_id": "req_x", **e}) + "\n")
        fh.write("not json, ignored\n")


def model_call(game, latency, outcome="ok", cost=0.0001):
    return {"service": game, "event": "model_call", "game": game, "model": "m", "latency_ms": latency,
            "outcome": outcome, "input_tokens": 100, "output_tokens": 20, "cost": cost}


def test_monitor_summary_and_quiet_day(tmp_path):
    mon = load_monitor()
    write_log(tmp_path, "quiz.log", [model_call("quiz", 1000 + i) for i in range(30)])
    write_log(tmp_path, "gateway.log", [{"service": "gateway", "event": "request", "status": 200, "latency_ms": 50}] * 30)
    s = mon.summarize(mon.read_lines(tmp_path, None))
    q = s["model_calls"]["quiz / m"]
    assert q["calls"] == 30 and q["error_rate"] == 0.0 and q["input_tokens"] == 3000
    assert q["p50_ms"] == pytest.approx(1014.5) and q["p95_ms"] == pytest.approx(1027.55)
    assert s["cost_by_day"] == {"2026-12-04": pytest.approx(0.003)}
    assert mon.alerts(s, mon.DEFAULTS) == []


def test_monitor_raises_each_alert(tmp_path):
    mon = load_monitor()
    entries = [model_call("kitchen", 20000, outcome="timeout" if i < 5 else "ok", cost=0.3) for i in range(25)]
    entries += [{"service": "kitchen", "event": "request_rejected", "reason": "forbidden", "status": 403}]
    entries += [{"service": "kitchen", "level": "ERROR", "event": "unhandled_error"}] * 21
    write_log(tmp_path, "kitchen.log", entries)
    found = "\n".join(mon.alerts(mon.summarize(mon.read_lines(tmp_path, None)), mon.DEFAULTS))
    assert "model p95" in found and "error rate 20.0%" in found and "model spend $7.50" in found
    assert "ERROR log lines" in found and "bypassed the gateway" in found


def test_monitor_exit_code_and_prune(tmp_path, monkeypatch):
    mon = load_monitor()
    write_log(tmp_path, "quiz.log", [model_call("quiz", 50000) for _ in range(3)])
    assert mon.main(["--logs", str(tmp_path), "--hours", "1000000"]) == 1  # p95 alert -> non-zero exit
    rotated = tmp_path / "quiz.log.2026-11-01"
    rotated.write_text("{}\n")
    old = time.time() - 30 * 86400
    os.utime(rotated, (old, old))
    monkeypatch.setenv("TRACE_DIR", str(tmp_path / "traces"))
    result = mon.prune(tmp_path)
    assert result["logs_removed"] == 1 and not rotated.exists() and (tmp_path / "quiz.log").exists()
