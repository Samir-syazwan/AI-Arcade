"""report.py: statistics, file formats, the spending stop and the confirmation prompt.

These tests use made-up call records (no services, no model). The live end-to-end run on the
practice model is in test_report_live.py (opt-in).
"""
from __future__ import annotations

import csv
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import report
from reporting import render, scenarios, stats
from reporting.services import Services

ROOT = Path(__file__).resolve().parents[2]
PRICE_IN, PRICE_OUT = 0.15, 0.60
T0 = datetime(2026, 12, 4, 6, 0, 0, tzinfo=timezone.utc)
SUMMARY_GAME_KEYS = {"runs", "calls_avg", "latency_call_avg", "latency_call_p50", "latency_call_p95", "latency_game_avg",
                     "latency_game_p95", "tokens_in_avg", "tokens_out_avg", "cost_game_avg", "cost_game_max", "error_rate"}


def rec(game, player, step, start_s, dur, tin, tout, outcome="ok", retries=0, model="m-1"):
    start = T0 + timedelta(seconds=start_s)
    return {"game": game, "step": step, "started_at": start.isoformat(), "ended_at": (start + timedelta(seconds=dur)).isoformat(),
            "duration_s": dur, "input_tokens": tin, "output_tokens": tout, "model": model, "outcome": outcome,
            "retries": retries, "player_id": player}


@pytest.fixture
def sample():
    records = [
        rec("mystery", "rpt-mystery-warmup", "suspect", 0, 1.0, 900, 90),  # warm-up: never counted
        rec("mystery", "rpt-mystery-1", "suspect", 10, 1.2, 300, 20),
        rec("mystery", "rpt-mystery-1", "files", 12, 0.8, 200, 40),
        rec("mystery", "rpt-mystery-2", "suspect", 20, 2.0, 310, 25, outcome="error"),
        rec("mystery", "rpt-mystery-2", "suspect", 23, 1.5, 310, 25, retries=1),
        rec("mystery", "rpt-mystery-2", "files", 25, 0.5, 210, 35),
        rec("quiz", "rpt-quiz-1", "question", 40, 3.0, 120, 30),
        rec("quiz", "someone-else", "question", 41, 3.0, 120, 30),  # not ours: unmatched, not counted
    ]
    run_map = {"rpt-mystery-1": ("mystery", 1), "rpt-mystery-2": ("mystery", 2), "rpt-quiz-1": ("quiz", 1)}
    return records, run_map


# ---------------- statistics ----------------
def test_percentile_is_linear_interpolation():
    assert stats.percentile([1, 2, 3, 4], 50) == 2.5
    assert stats.percentile([1, 2, 3, 4], 95) == pytest.approx(3.85)
    assert stats.percentile([4, 1, 3, 2], 0) == 1 and stats.percentile([4, 1, 3, 2], 100) == 4
    assert stats.percentile([7.0], 95) == 7.0
    assert stats.percentile([], 50) == 0.0


def test_rows_leave_out_warmups_and_strangers(sample):
    records, run_map = sample
    rows, unmatched = stats.to_rows(records, run_map, PRICE_IN, PRICE_OUT)
    assert len(rows) == 6 and unmatched == 1
    assert {r["run"] for r in rows if r["game"] == "mystery"} == {1, 2}
    assert all(r["input_tokens"] != 900 for r in rows)
    assert [r["game"] for r in rows] == ["mystery"] * 5 + ["quiz"]  # grouped by game, then run, then time


def test_cost_is_tokens_times_price(sample):
    rows, _ = stats.to_rows(*sample, PRICE_IN, PRICE_OUT)
    for r in rows:
        expected = (r["input_tokens"] * PRICE_IN + r["output_tokens"] * PRICE_OUT) / 1_000_000
        assert r["cost_usd"] == pytest.approx(expected, abs=1e-10)


def test_game_stats(sample):
    rows, _ = stats.to_rows(*sample, PRICE_IN, PRICE_OUT)
    m = stats.game_stats([r for r in rows if r["game"] == "mystery"])
    assert m["runs"] == 2 and m["calls_avg"] == 2.5 and m["calls_max"] == 3
    assert m["latency_game_avg"] == pytest.approx(((12.8 - 10) + (25.5 - 20)) / 2)  # span of each run's calls
    assert m["tokens_in_avg"] == pytest.approx((500 + 830) / 2)
    assert m["error_rate"] == 0.2 and m["retry_rate"] == 0.2  # 1 of 5 calls each
    assert m["cost_game_max"] >= m["cost_game_avg"] > 0


def test_summary_has_the_briefs_keys(sample):
    rows, _ = stats.to_rows(*sample, PRICE_IN, PRICE_OUT)
    s = stats.summarize(rows, price_in=PRICE_IN, price_out=PRICE_OUT, model="m-1", date="2026-12-04")
    assert {"price_input_per_m", "price_output_per_m", "model", "date"} <= s.keys()
    assert s["price_input_per_m"] == PRICE_IN and s["model"] == "m-1" and s["date"] == "2026-12-04"
    for game in ("mystery", "quiz"):
        assert SUMMARY_GAME_KEYS <= s[game].keys()
    assert "kitchen" not in s  # a game that was not played is left out, not filled with zeros
    per_game = (s["mystery"]["cost_game_avg"] + s["quiz"]["cost_game_avg"]) / 2
    assert s["cost_per_100_games"] == pytest.approx(per_game * 100) and s["cost_per_1000_games"] == pytest.approx(per_game * 1000)


def test_costliest_step(sample):
    rows, _ = stats.to_rows(*sample, PRICE_IN, PRICE_OUT)
    steps = stats.step_costs(rows)
    assert (steps[0]["game"], steps[0]["step"]) == ("mystery", "suspect")
    assert sum(s["share"] for s in steps) == pytest.approx(1.0)


# ---------------- files: the grader recomputes summary.json from the CSV ----------------
def grader_recompute(csv_path: Path, price_in: float, price_out: float) -> dict:
    """An independent re-implementation, using only the CSV, of what the checker does."""
    with open(csv_path, newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        assert reader.fieldnames == ["game", "run", "step", "started_at", "ended_at", "latency_s", "input_tokens",
                                     "output_tokens", "cost_usd", "outcome", "retries", "model"]
        rows = list(reader)
    out = {}
    for game in sorted({r["game"] for r in rows}):
        g = [r for r in rows if r["game"] == game]
        runs = sorted({int(r["run"]) for r in g})
        per = {n: [r for r in g if int(r["run"]) == n] for n in runs}
        for r in g:
            cost = (int(r["input_tokens"]) * price_in + int(r["output_tokens"]) * price_out) / 1e6
            assert abs(float(r["cost_usd"]) - cost) < 1e-9 and "e" not in r["cost_usd"].lower()
        span = [max(datetime.fromisoformat(r["ended_at"]) for r in v).timestamp()
                - min(datetime.fromisoformat(r["started_at"]) for r in v).timestamp() for v in per.values()]
        cost_run = [sum(float(r["cost_usd"]) for r in v) for v in per.values()]
        lat = sorted(float(r["latency_s"]) for r in g)
        out[game] = {
            "runs": len(runs),
            "calls_avg": len(g) / len(runs),
            "latency_call_avg": sum(lat) / len(lat),
            "latency_call_p50": stats.percentile(lat, 50),
            "latency_game_avg": sum(span) / len(span),
            "tokens_in_avg": sum(int(r["input_tokens"]) for r in g) / len(runs),
            "cost_game_avg": sum(cost_run) / len(cost_run),
            "cost_game_max": max(cost_run),
            "error_rate": sum(r["outcome"] != "ok" for r in g) / len(g),
        }
    return out


def test_summary_can_be_recomputed_from_the_csv(sample, tmp_path):
    rows, _ = stats.to_rows(*sample, PRICE_IN, PRICE_OUT)
    render.write_csv(tmp_path / "c.csv", rows)
    summary = stats.summarize(render.read_csv(tmp_path / "c.csv"), price_in=PRICE_IN, price_out=PRICE_OUT, model="m-1", date="d")
    again = grader_recompute(tmp_path / "c.csv", PRICE_IN, PRICE_OUT)
    for game, numbers in again.items():
        for key, value in numbers.items():
            assert summary[game][key] == pytest.approx(value, rel=1e-6, abs=1e-6), (game, key)
    # And the summary built from the in-memory rows equals the one built from the file.
    assert stats.summarize(rows, price_in=PRICE_IN, price_out=PRICE_OUT, model="m-1", date="d") == summary


def test_markdown_has_every_required_part(sample, tmp_path):
    rows, _ = stats.to_rows(*sample, PRICE_IN, PRICE_OUT)
    summary = stats.summarize(rows, price_in=PRICE_IN, price_out=PRICE_OUT, model="m-1", date="2026-12-04")
    run = scenarios.Run("mystery", 1, "rpt-mystery-1", started=0, ended=4.0,
                        actions=[{"game": "mystery", "run": 1, "name": "interrogate", "seconds": 1.4, "first_token_s": 0.3}])
    meta = {"runs": 2, "max_cost": 2.0, "stopped": False, "spent": 0.001, "calls_total": 8, "failed_runs": "",
            "unmatched": 1, "started": "s", "finished": "f", "files": ["a.csv", "summary.json", "a.md"]}
    before = json.loads(json.dumps(summary))
    before["mystery"]["cost_game_avg"] *= 2
    render.write_markdown(tmp_path / "r.md", summary=summary, rows=rows, runs=[run], practice=False, meta=meta,
                          compare=before, change="shorter suspect prompt")
    text = (tmp_path / "r.md").read_text(encoding="utf-8")
    for needle in ["Model calls per game", "Latency per call", "Latency per player action", "Latency per whole game",
                   "Tokens per game", "Cost per game", "Error and retry rate", "Per 100 games", "per 1,000 games",
                   "most expensive step", "Change tested: shorter suspect prompt", "-50.0%", "Whole arcade"]:
        assert needle in text, needle
    assert "Practice run" not in text


# ---------------- the run loop: spending stop, warm-ups, failures ----------------
class FakeServices:
    secret = "s" * 64

    def __init__(self, calls_per_run: int, tokens: int):
        self.urls = {g: f"http://{g}" for g in stats.GAMES}
        self.calls_per_run, self.tokens = calls_per_run, tokens
        self.pending: dict[str, list] = {g: [] for g in stats.GAMES}

    def new_records(self, game):
        out, self.pending[game] = self.pending[game], []
        return out


@pytest.fixture
def fake_play(monkeypatch):
    def install(services: FakeServices, fail: set | None = None):
        played = []

        def play(game, url, secret, label, pid):
            played.append((game, label))
            services.pending[game] += [rec(game, pid, "step", len(played), 0.1, services.tokens, 0)
                                       for _ in range(services.calls_per_run)]
            run = scenarios.Run(game, label, pid, started=0, ended=1)
            if fail and (game, label) in fail:
                run.ok, run.error = False, "ScenarioError: boom"
            return run

        monkeypatch.setattr(scenarios, "play", play)
        return played
    return install


def test_warmup_is_played_first_and_not_counted(fake_play):
    services = FakeServices(calls_per_run=2, tokens=10)
    played = fake_play(services)
    result = report.run_games(services, ["mystery", "quiz"], 2, 100.0, 1.0, 1.0, log=lambda *_: None)
    assert played == [("mystery", "warmup"), ("mystery", 1), ("mystery", 2), ("quiz", "warmup"), ("quiz", 1), ("quiz", 2)]
    assert set(result["run_map"].values()) == {("mystery", 1), ("mystery", 2), ("quiz", 1), ("quiz", 2)}
    assert len(result["records"]) == 12 and len(result["runs"]) == 4  # warm-up calls recorded (they cost money) ...
    rows, unmatched = stats.to_rows(result["records"], result["run_map"], 1.0, 1.0)
    assert len(rows) == 8 and unmatched == 0  # ... but not reported


def test_spending_limit_stops_new_games(fake_play):
    # Each run costs 3 calls x 100,000 input tokens x $1/M = $0.30; the limit is $1.00.
    services = FakeServices(calls_per_run=3, tokens=100_000)
    played = fake_play(services)
    result = report.run_games(services, ["mystery", "kitchen", "quiz"], 20, 1.0, 1.0, 0.0, log=lambda *_: None)
    assert result["stopped"] is True
    assert len(played) == 4  # 0.3, 0.6, 0.9, 1.2: the fifth game never starts
    assert result["spent"] == pytest.approx(1.2)


def test_failed_runs_are_listed(fake_play):
    services = FakeServices(calls_per_run=1, tokens=1)
    fake_play(services, fail={("kitchen", 2)})
    result = report.run_games(services, ["kitchen"], 3, 10.0, 1.0, 1.0, log=lambda *_: None)
    assert result["failed"] == ["kitchen 2"] and len(result["runs"]) == 3


# ---------------- the command: plan, confirmation, defaults ----------------
def test_plan_shows_expected_calls():
    text = report.plan_text(["mystery", "quiz"], 20, "m-1", False, 2.0, 0.15, 0.6)
    assert "REAL MODEL" in text and "21 = 105" in text and "21 = 630" in text
    assert f"about {21 * (report.EXPECTED_CALLS['mystery'] + report.EXPECTED_CALLS['quiz'])}" in text


def test_answering_no_plays_nothing(monkeypatch, tmp_path):
    started = []
    monkeypatch.setattr(report, "Services", lambda *a, **k: started.append(1))
    monkeypatch.setattr("builtins.input", lambda prompt: "n")
    assert report.main(["--model", "fake", "--runs", "1", "--out", str(tmp_path)]) == 1
    assert not started and not list(tmp_path.iterdir())


def test_closed_input_counts_as_no(monkeypatch):
    def eof(prompt):
        raise EOFError
    monkeypatch.setattr("builtins.input", eof)
    assert report.confirm() is False


def test_practice_runs_write_elsewhere_by_default():
    # Practice numbers must never land where the hand-in files go.
    src = (ROOT / "report.py").read_text(encoding="utf-8")
    assert '"practice" if practice' in src


def test_harness_ceilings_match_the_services():
    """MAX_CALLS repeats the harness limits; keep them in step with the services' own constants."""
    mystery = (ROOT / "services/mystery/config.py").read_text(encoding="utf-8")
    kitchen = (ROOT / "services/kitchen/rules.py").read_text(encoding="utf-8")
    quiz = (ROOT / "services/quiz/rules.py").read_text(encoding="utf-8")
    per_action = int(re.search(r"MAX_MODEL_CALLS_PER_ACTION = (\d+)", mystery).group(1))
    actions = len(scenarios.MYSTERY_QUESTIONS) + 4  # + room search, file search, accuse, confirm
    assert report.MAX_CALLS["mystery"] == per_action * actions
    assert report.MAX_CALLS["kitchen"] == int(re.search(r"MAX_MODEL_CALLS_PER_JOB = (\d+)", kitchen).group(1))
    tries = int(re.search(r"QUESTION_TRIES = (\d+)", quiz).group(1))
    assert "MAX_MODEL_CALLS_PER_ROUND = QUESTION_TRIES * 6" in quiz
    assert report.MAX_CALLS["quiz"] == tries * 6 * scenarios.QUIZ_ROUNDS


def test_service_settings_follow_the_chosen_model(monkeypatch, tmp_path):
    monkeypatch.setenv("LLM_PROVIDER", "something-else")
    monkeypatch.setenv("LOG_DIR", "/elsewhere")
    practice = Services(["quiz"], tmp_path, practice=True).base_env()
    assert practice["LLM_PROVIDER"] == "fake" and practice["FAKE_MODE"] == "ok"  # never paid, whatever .env says
    assert Services(["quiz"], tmp_path, practice=False).base_env()["LLM_PROVIDER"] == "real"
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")  # a real run keeps the vendor chosen in .env
    assert Services(["quiz"], tmp_path, practice=False).base_env()["LLM_PROVIDER"] == "anthropic"
    assert "LOG_DIR" not in practice and str(tmp_path) in practice["MYSTERY_DB"]  # throw-away databases
    a, b = Services(["quiz"], tmp_path, True), Services(["quiz"], tmp_path, True)
    assert len(a.secret) == 64 and a.secret != b.secret  # a fresh internal secret per run
