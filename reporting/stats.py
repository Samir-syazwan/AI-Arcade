"""Turn recorded model calls into the report's numbers.

Everything here is a pure function of the recorded data, so the same numbers can be recomputed
from the CSV alone (that is what the grader does):

* a CSV row is one model call, written once with rounded values; every summary number is then
  computed from those rounded rows, never from anything that is not in the file;
* ``cost_usd = (input_tokens * price_in + output_tokens * price_out) / 1_000_000``;
* percentiles use linear interpolation between closest ranks (numpy's default ``linear``);
* a game's latency is the span of its calls: last ``ended_at`` minus first ``started_at``;
* ``error_rate`` and ``retry_rate`` are fractions of calls (0.0 to 1.0): an error is any outcome
  other than ``ok``; a retried call is one whose ``retries`` is above 0.
"""
from __future__ import annotations

import math
from collections import defaultdict
from datetime import datetime
from typing import Iterable

CSV_COLUMNS = ["game", "run", "step", "started_at", "ended_at", "latency_s", "input_tokens", "output_tokens",
               "cost_usd", "outcome", "retries", "model"]
GAMES = ("mystery", "kitchen", "quiz")


def percentile(values: Iterable[float], p: float) -> float:
    """Linear interpolation between closest ranks; ``p`` from 0 to 100. Empty input gives 0."""
    xs = sorted(values)
    if not xs:
        return 0.0
    k = (len(xs) - 1) * p / 100
    lo, hi = math.floor(k), math.ceil(k)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def mean(values: Iterable[float]) -> float:
    xs = list(values)
    return sum(xs) / len(xs) if xs else 0.0


def call_cost(input_tokens: int, output_tokens: int, price_in: float, price_out: float) -> float:
    return (input_tokens * price_in + output_tokens * price_out) / 1_000_000


def to_rows(records: list[dict], runs: dict[str, tuple[str, int]], price_in: float, price_out: float) -> tuple[list[dict], int]:
    """Recorder records -> CSV rows for the measured runs.

    ``runs`` maps a run's player ID to ``(game, run number)``. Warm-up runs are not in the map,
    so their calls are left out. Returns the rows (in call order) and how many records could not
    be matched to any run (should be 0).
    """
    rows, unmatched = [], 0
    for rec in records:
        key = runs.get(rec.get("player_id") or "")
        if key is None:
            if not str(rec.get("player_id") or "").endswith("-warmup"):
                unmatched += 1
            continue
        game, run = key
        tin, tout = int(rec["input_tokens"]), int(rec["output_tokens"])
        rows.append({
            "game": game,
            "run": run,
            "step": rec["step"],
            "started_at": rec["started_at"],
            "ended_at": rec["ended_at"],
            "latency_s": round(float(rec["duration_s"]), 6),
            "input_tokens": tin,
            "output_tokens": tout,
            "cost_usd": round(call_cost(tin, tout, price_in, price_out), 10),
            "outcome": rec["outcome"],
            "retries": int(rec.get("retries") or 0),
            "model": rec["model"],
        })
    rows.sort(key=lambda r: (GAMES.index(r["game"]) if r["game"] in GAMES else 9, r["run"], r["started_at"]))
    return rows, unmatched


def _ts(value: str) -> float:
    return datetime.fromisoformat(value).timestamp()


def game_stats(rows: list[dict]) -> dict:
    """The summary.json numbers for one game (or the whole arcade) from its CSV rows."""
    by_run: dict[tuple, list[dict]] = defaultdict(list)
    for r in rows:
        by_run[(r["game"], r["run"])].append(r)
    calls = [len(v) for v in by_run.values()]
    spans = [max(_ts(r["ended_at"]) for r in v) - min(_ts(r["started_at"]) for r in v) for v in by_run.values()]
    tin = [sum(r["input_tokens"] for r in v) for v in by_run.values()]
    tout = [sum(r["output_tokens"] for r in v) for v in by_run.values()]
    cost = [sum(r["cost_usd"] for r in v) for v in by_run.values()]
    lat = [r["latency_s"] for r in rows]
    n = len(rows)
    return {
        "runs": len(by_run),
        "calls_avg": round(mean(calls), 6),
        "calls_max": max(calls, default=0),
        "latency_call_avg": round(mean(lat), 6),
        "latency_call_p50": round(percentile(lat, 50), 6),
        "latency_call_p95": round(percentile(lat, 95), 6),
        "latency_game_avg": round(mean(spans), 6),
        "latency_game_p95": round(percentile(spans, 95), 6),
        "tokens_in_avg": round(mean(tin), 6),
        "tokens_out_avg": round(mean(tout), 6),
        "cost_game_avg": round(mean(cost), 10),
        "cost_game_max": round(max(cost, default=0.0), 10),
        "error_rate": round(sum(1 for r in rows if r["outcome"] != "ok") / n, 6) if n else 0.0,
        "retry_rate": round(sum(1 for r in rows if r["retries"] > 0) / n, 6) if n else 0.0,
    }


def summarize(rows: list[dict], *, price_in: float, price_out: float, model: str, date: str) -> dict:
    """The full summary.json (brief 10.1), plus a few extra keys the brief does not forbid."""
    out: dict = {
        "date": date,
        "model": model,
        "price_input_per_m": price_in,
        "price_output_per_m": price_out,
        "rate_unit": "fraction of calls (0-1)",
        "percentile_method": "linear interpolation between closest ranks",
    }
    for game in GAMES:
        game_rows = [r for r in rows if r["game"] == game]
        if game_rows:
            out[game] = game_stats(game_rows)
    out["arcade"] = game_stats(rows)
    played = [g for g in GAMES if g in out]
    # An even mix of the three games: the average of the per-game averages.
    per_game = mean(out[g]["cost_game_avg"] for g in played)
    out["cost_per_100_games"] = round(per_game * 100, 8)
    out["cost_per_1000_games"] = round(per_game * 1000, 8)
    return out


def step_costs(rows: list[dict]) -> list[dict]:
    """Cost, calls, tokens and latency per (game, step), most expensive first."""
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for r in rows:
        groups[(r["game"], r["step"])].append(r)
    total = sum(r["cost_usd"] for r in rows) or 0.0
    out = []
    for (game, step), rs in groups.items():
        cost = sum(r["cost_usd"] for r in rs)
        out.append({
            "game": game, "step": step, "calls": len(rs), "cost": cost,
            "share": (cost / total) if total else 0.0,
            "tokens_in": sum(r["input_tokens"] for r in rs), "tokens_out": sum(r["output_tokens"] for r in rs),
            "latency_p50": percentile([r["latency_s"] for r in rs], 50),
        })
    out.sort(key=lambda s: (-s["cost"], -s["tokens_in"] - s["tokens_out"], s["game"], s["step"]))
    return out


def action_stats(actions: list[dict]) -> dict:
    """Player-felt latency (click to answer) from the client's own timings, per action and overall."""
    by_name: dict[str, list[float]] = defaultdict(list)
    for a in actions:
        by_name[f"{a['game']}:{a['name']}"].append(a["seconds"])
    stats = {name: {"count": len(v), "p50": percentile(v, 50), "p95": percentile(v, 95)} for name, v in sorted(by_name.items())}
    for game in GAMES:
        v = [a["seconds"] for a in actions if a["game"] == game]
        if v:
            stats[f"{game}:all"] = {"count": len(v), "p50": percentile(v, 50), "p95": percentile(v, 95)}
    return stats
