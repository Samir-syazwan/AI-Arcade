"""Write the report files: the per-call CSV, summary.json and the readable Markdown report."""
from __future__ import annotations

import csv
import json
from pathlib import Path

from reporting.stats import CSV_COLUMNS, GAMES, action_stats, mean, percentile, step_costs

TITLES = {"mystery": "Midnight Mansion", "kitchen": "Fridge Wars", "quiz": "Quiz Showdown", "arcade": "Whole arcade"}
SCENARIOS = {
    "mystery": "3 interrogations (streamed), 1 room search, 1 file search, 1 accusation (accuse + confirm)",
    "kitchen": "one order of five ingredients (rice, eggs, spinach, garlic, onion), no allergies, wait for the verdict",
    "quiz": "5 rounds on Space, always answering option A",
}


def write_csv(path: Path, rows: list[dict]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=CSV_COLUMNS, lineterminator="\n")
        w.writeheader()
        for r in rows:
            # Fixed decimals (no 1e-05 notation); the values are already rounded to these places.
            w.writerow({**{k: r[k] for k in CSV_COLUMNS}, "latency_s": f"{r['latency_s']:.6f}", "cost_usd": f"{r['cost_usd']:.10f}"})


def read_csv(path: Path) -> list[dict]:
    """The CSV back as typed rows (used by the tests and by --from-csv)."""
    with open(path, newline="", encoding="utf-8") as fh:
        out = []
        for r in csv.DictReader(fh):
            out.append({**r, "run": int(r["run"]), "latency_s": float(r["latency_s"]), "input_tokens": int(r["input_tokens"]),
                        "output_tokens": int(r["output_tokens"]), "cost_usd": float(r["cost_usd"]), "retries": int(r["retries"])})
        return out


def write_json(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def _usd(x: float) -> str:
    if x == 0:
        return "$0"
    return f"${x:.4f}" if x >= 0.01 else f"${x:.6f}"


def _s(x: float) -> str:
    return f"{x:.3f} s" if x < 10 else f"{x:.1f} s"


def _pct(x: float) -> str:
    return f"{x * 100:.1f}%"


def _game_table(key: str, st: dict, runs: list, actions: list[dict], rows: list[dict]) -> list[str]:
    cost_by_run: dict[tuple, float] = {}
    for r in rows:
        if key == "arcade" or r["game"] == key:
            cost_by_run[(r["game"], r["run"])] = cost_by_run.get((r["game"], r["run"]), 0.0) + r["cost_usd"]
    worst = max(cost_by_run, key=cost_by_run.get) if cost_by_run else None
    my_actions = [a for a in actions if key == "arcade" or a["game"] == key]
    act = [a["seconds"] for a in my_actions]
    walls = [r.seconds for r in runs if key == "arcade" or r.game == key]
    lines = [
        f"### {TITLES[key]}",
        "",
        "| Column | Value |",
        "|---|---|",
        f"| Model calls per game | average **{st['calls_avg']:.2f}**, maximum **{st['calls_max']}** |",
        f"| Latency per call | average {_s(st['latency_call_avg'])}, p50 {_s(st['latency_call_p50'])}, p95 {_s(st['latency_call_p95'])} |",
        f"| Latency per player action | p50 **{_s(percentile(act, 50))}**, p95 **{_s(percentile(act, 95))}** ({len(act)} actions) |",
        f"| Latency per whole game | average {_s(st['latency_game_avg'])}, p95 {_s(st['latency_game_p95'])} (first model call to last); "
        f"wall clock as played: average {_s(mean(walls))}, p95 {_s(percentile(walls, 95))} |",
        f"| Tokens per game | input {st['tokens_in_avg']:.0f}, output {st['tokens_out_avg']:.0f} (average) |",
        f"| Cost per game | average **{_usd(st['cost_game_avg'])}**, most expensive run {_usd(st['cost_game_max'])}"
        + (f" ({worst[0]} run {worst[1]})" if worst else "") + " |",
        f"| Error and retry rate | errors {_pct(st['error_rate'])}, retried {_pct(st['retry_rate'])} of {sum(1 for r in rows if key == 'arcade' or r['game'] == key)} calls |",
        "",
    ]
    return lines


def write_markdown(path: Path, *, summary: dict, rows: list[dict], runs: list, practice: bool, meta: dict,
                   compare: dict | None = None, change: str | None = None) -> None:
    actions = [a for r in runs for a in r.actions]
    played = [g for g in GAMES if g in summary]
    L: list[str] = [f"# Cost and latency report — {summary['date']}", ""]
    if practice:
        L += [
            "> **Practice run (free practice model).** Token counts come from the practice model, which counts about four",
            "> characters per token of the real prompts and replies; costs are what those counts **would** cost at the",
            "> configured prices. Latency here is the software only (the practice model answers instantly). Nothing was",
            "> spent. This run checks the measuring pipeline; the real benchmark needs a real-model run (`--model real`).",
            "",
        ]
    L += [
        "## Setup",
        "",
        f"- Model: `{summary['model']}`; prices from `.env`: input ${summary['price_input_per_m']} and output ${summary['price_output_per_m']} per million tokens",
        f"- Runs: {meta['runs']} measured game(s) per game, after one warm-up game per game that is not counted"
        + (f"; **stopped early** at the spending limit (${meta['max_cost']:.2f})" if meta.get("stopped") else f"; spending limit ${meta['max_cost']:.2f} (not reached)"),
        f"- {'Projected cost' if practice else 'Spent'} including warm-ups: {_usd(meta['spent'])}; model calls recorded: {meta['calls_total']} (warm-ups included), {len(rows)} in the report",
        f"- Failed runs: {meta['failed_runs'] or 'none'}; calls that could not be matched to a run: {meta['unmatched']}",
        f"- Started {meta['started']}, finished {meta['finished']}",
        "",
        "Fixed scenarios:",
        "",
    ]
    L += [f"- **{TITLES[g]}**: {SCENARIOS[g]}" for g in played]
    L += ["", "## Results per game", ""]
    for g in played:
        L += _game_table(g, summary[g], runs, actions, rows)
    L += _game_table("arcade", summary["arcade"], runs, actions, rows)

    L += ["### Player-action latency by action", "", "| Action | Count | p50 | p95 |", "|---|---|---|---|"]
    for name, st in action_stats(actions).items():
        if name.endswith(":all"):
            continue
        game, act = name.split(":", 1)
        L.append(f"| {TITLES[game]}: {act} | {st['count']} | {_s(st['p50'])} | {_s(st['p95'])} |")
    firsts = [a["first_token_s"] for a in actions if a.get("first_token_s") is not None]
    if firsts:
        L += ["", f"Streamed interrogations show their first words after p50 {_s(percentile(firsts, 50))}, p95 {_s(percentile(firsts, 95))}."]

    L += ["", "## Estimated cost", "",
          f"- **Per 100 games: {_usd(summary['cost_per_100_games'])}**; **per 1,000 games: {_usd(summary['cost_per_1000_games'])}** "
          "(an even mix of the three games: the average of the three per-game averages)",
          ]
    for g in played:
        L.append(f"- {TITLES[g]} only: {_usd(summary[g]['cost_game_avg'] * 100)} per 100, {_usd(summary[g]['cost_game_avg'] * 1000)} per 1,000")

    steps = step_costs(rows)
    L += ["", "## Which step costs the most", ""]
    if steps:
        top = steps[0]
        L.append(f"The most expensive step is **{TITLES[top['game']]} → `{top['step']}`**: {_pct(top['share'])} of all cost "
                 f"({top['calls']} calls, {top['tokens_in']:,} input and {top['tokens_out']:,} output tokens).")
        L += ["", "| Game | Step | Calls | Input tokens | Output tokens | Cost | Share | p50 latency |", "|---|---|---|---|---|---|---|---|"]
        for s in steps[:10]:
            L.append(f"| {TITLES[s['game']]} | `{s['step']}` | {s['calls']} | {s['tokens_in']:,} | {s['tokens_out']:,} | {_usd(s['cost'])} | {_pct(s['share'])} | {_s(s['latency_p50'])} |")

    L += ["", "## One change to cut cost or latency", ""]
    if compare:
        L += [f"Change tested: {change or '(not described)'}", "",
              "Re-run with the change against the previous summary (`--compare`):", "",
              "| Game | Measure | Before | After | Change |", "|---|---|---|---|---|"]
        # The whole-arcade row only means something when the same games were played both times.
        whole = ["arcade"] if all(g in played for g in GAMES if g in compare) else []
        for g in played + whole:
            if g not in compare:
                continue
            for key, label, fmt in [("calls_avg", "calls per game", lambda v: f"{v:.2f}"),
                                    ("latency_call_p50", "call p50", _s), ("latency_game_avg", "game latency", _s),
                                    ("tokens_in_avg", "input tokens per game", lambda v: f"{v:.0f}"),
                                    ("tokens_out_avg", "output tokens per game", lambda v: f"{v:.0f}"),
                                    ("cost_game_avg", "cost per game", _usd)]:
                before, after = compare[g][key], summary[g][key]
                delta = f"{(after - before) / before * 100:+.1f}%" if before else "n/a"
                L.append(f"| {TITLES[g]} | {label} | {fmt(before)} | {fmt(after)} | {delta} |")
    else:
        L += ["Not tested yet: a change is chosen from the real run's costliest step above and checked by re-running with",
              "`--compare <previous summary.json> --change \"<what changed>\"`, which adds a before/after table here."]

    L += ["", "## How the numbers are made", "",
          "- Every model call is recorded inside the services by `shared/logs.py` → `shared/recorder.py` (one JSON line per call)"
          " with the token counts **from the model's own reply**; the CSV is those calls, one row each, warm-ups left out",
          "- Each run plays with its own player ID, so each call is matched to its run by the player ID the services record",
          "- `cost_usd` = input tokens × input price + output tokens × output price, per million; every summary number is computed from the CSV rows",
          "- Percentiles: linear interpolation between closest ranks. Game latency: first call's start to last call's end."
          " Player-action latency: the client's own timing from request to complete answer (what the player waits for)",
          "- Error rate: calls whose outcome is not `ok`. Retry rate: calls the model client had to retry (`retries` > 0)",
          "- The harness caps each game's spending on top of the spending limit (HARNESS.md)",
          "", "Files: `" + "`, `".join(meta["files"]) + "`", ""]
    path.write_text("\n".join(L), encoding="utf-8")
