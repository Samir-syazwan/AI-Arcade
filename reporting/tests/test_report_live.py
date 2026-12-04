"""report.py end to end on the practice model: starts the three real services (free, no paid calls).

Off by default because it starts three processes. Run with:
    ARCADE_INTEGRATION=1 pytest reporting/tests/test_report_live.py
"""
from __future__ import annotations

import json
import os

import pytest

import report
from reporting import render, stats
from reporting.services import INTERPRETERS
from reporting.tests.test_report import SUMMARY_GAME_KEYS, grader_recompute

pytestmark = [
    pytest.mark.skipif(os.environ.get("ARCADE_INTEGRATION") != "1", reason="set ARCADE_INTEGRATION=1"),
    pytest.mark.skipif(not all(p.exists() for p in INTERPRETERS.values()), reason="a service interpreter is missing"),
]


def test_practice_report_end_to_end(tmp_path, monkeypatch):
    monkeypatch.setenv("PRICE_INPUT_PER_M", "0.15")
    monkeypatch.setenv("PRICE_OUTPUT_PER_M", "0.60")
    assert report.main(["--model", "fake", "--runs", "2", "--yes", "--out", str(tmp_path), "--date", "2026-01-02"]) == 0

    csv_path = tmp_path / "cost_report_2026-01-02.csv"
    summary = json.loads((tmp_path / "summary.json").read_text(encoding="utf-8"))
    md = (tmp_path / "cost_report_2026-01-02.md").read_text(encoding="utf-8")
    rows = render.read_csv(csv_path)

    assert summary["model"] == "fake-model" and summary["price_input_per_m"] == 0.15
    for game in stats.GAMES:
        g = [r for r in rows if r["game"] == game]
        assert {r["run"] for r in g} == {1, 2}  # warm-up left out
        assert summary[game]["runs"] == 2 and SUMMARY_GAME_KEYS <= summary[game].keys()
        # The practice model makes exactly the expected calls (no retries), so the prompt's estimate is right.
        assert summary[game]["calls_avg"] == report.EXPECTED_CALLS[game]
        assert summary[game]["error_rate"] == 0 and all(r["model"] == "fake-model" for r in g)
        assert all(r["input_tokens"] > 0 and r["output_tokens"] > 0 for r in g)

    again = grader_recompute(csv_path, 0.15, 0.60)
    for game, numbers in again.items():
        for key, value in numbers.items():
            assert summary[game][key] == pytest.approx(value, rel=1e-6, abs=1e-6), (game, key)
    assert "Practice run" in md and "calls that could not be matched to a run: 0" in md
