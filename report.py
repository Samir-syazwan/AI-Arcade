"""Cost and latency report (brief section 7).

Plays each game's fixed scenario against the real game services, records every model call with the
model's own token counts, and writes:

    <out>/cost_report_<date>.csv   one row per model call (warm-ups left out)
    <out>/summary.json             the numbers the report shows, computed from the CSV rows
    <out>/cost_report_<date>.md    the readable report, incl. cost per 100 and per 1,000 games

Examples
    python report.py --model fake --runs 2          # free practice run (writes to reports/practice/)
    python report.py --runs 20                      # model from .env; asks "Continue? (y/n)" first
    python report.py --runs 20 --yes                # no question (the brief's report_command)
    python report.py --runs 20 --compare reports/summary.json --change "host uses a shorter prompt" --out reports/variant

Paid runs: with a real model every game makes paid calls. The script shows the expected number of
calls and asks first (unless --yes), and stops starting new games once --max-cost (USD, default
REPORT_MAX_COST or 2.00) has been spent, warm-ups included. Prices come from PRICE_INPUT_PER_M and
PRICE_OUTPUT_PER_M in .env, so a price change needs no code change.
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from reporting import render, scenarios, stats  # noqa: E402
from reporting.services import Services  # noqa: E402
from shared.arcade import setting  # noqa: E402  (loads .env; real environment variables win)

# Model calls per game for the fixed scenarios when nothing is retried, counted on the practice model
# (same code path as the real model; see the practice report). Used for the "expected calls" prompt.
EXPECTED_CALLS = {"mystery": 5, "kitchen": 4, "quiz": 30}
# The harness ceilings (services/mystery/config.py, services/kitchen/rules.py, services/quiz/rules.py):
# mystery 2 calls per action x 7 actions, kitchen 20 per job, quiz 18 per round x 5 rounds.
MAX_CALLS = {"mystery": 14, "kitchen": 20, "quiz": 90}


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Play fixed scenarios and report model cost and latency.")
    p.add_argument("--runs", type=int, default=20, help="measured games per game (default 20); one warm-up is added")
    p.add_argument("--yes", action="store_true", help="do not ask 'Continue? (y/n)'")
    p.add_argument("--model", choices=["fake", "real"], default=None,
                   help="fake = free practice model; real = the model in .env (paid). Default: LLM_PROVIDER")
    p.add_argument("--games", nargs="+", choices=list(stats.GAMES), default=list(stats.GAMES))
    p.add_argument("--max-cost", type=float, default=None, help="spending limit in USD (default REPORT_MAX_COST or 2.00)")
    p.add_argument("--out", type=Path, default=None, help="output folder (default reports/, or reports/practice/ for fake)")
    p.add_argument("--date", default=None, help="date for the file names (default today, YYYY-MM-DD)")
    p.add_argument("--compare", type=Path, default=None, help="an earlier summary.json: adds a before/after table")
    p.add_argument("--change", default=None, help="what changed since the --compare run (one sentence)")
    args = p.parse_args(argv)
    if args.runs < 1:
        p.error("--runs must be at least 1")
    return args


def plan_text(games: list[str], runs: int, model: str, practice: bool, max_cost: float, price_in: float, price_out: float) -> str:
    per_game = runs + 1
    expected = sum(EXPECTED_CALLS[g] * per_game for g in games)
    ceiling = sum(MAX_CALLS[g] * per_game for g in games)
    lines = [
        f"Model: {model} ({'free practice model' if practice else 'REAL MODEL: every call is paid'})",
        f"Prices per million tokens: input ${price_in}, output ${price_out}",
        f"Games: {', '.join(games)} - {runs} measured + 1 warm-up each = {per_game * len(games)} games",
        f"Expected model calls: about {expected} (at most {ceiling} if every retry the harness allows happens)",
    ]
    for g in games:
        lines.append(f"  {g}: about {EXPECTED_CALLS[g]} per game x {per_game} = {EXPECTED_CALLS[g] * per_game}")
    lines.append(f"Spending limit: ${max_cost:.2f} (no new game starts once it is reached)")
    return "\n".join(lines)


def confirm(prompt: str = "Continue? (y/n) ") -> bool:
    try:
        return input(prompt).strip().lower() in {"y", "yes"}
    except EOFError:
        return False


def run_games(services, games: list[str], runs: int, max_cost: float, price_in: float, price_out: float, log=print) -> dict:
    """Play warm-up + measured runs per game, reading the recorder after each game."""
    records: list[dict] = []
    run_map: dict[str, tuple[str, int]] = {}
    played: list[scenarios.Run] = []
    spent, stopped, failed = 0.0, False, []
    for game in games:
        for label in ["warmup", *range(1, runs + 1)]:
            if spent >= max_cost:
                stopped = True
                break
            pid = f"rpt-{game}-{label}"
            if label != "warmup":
                run_map[pid] = (game, label)
            run = scenarios.play(game, services.urls[game], services.secret, label, pid)
            time.sleep(0.05)
            new = services.new_records(game)
            records += new
            spent += sum(stats.call_cost(int(r["input_tokens"]), int(r["output_tokens"]), price_in, price_out) for r in new)
            if label != "warmup":
                played.append(run)
                if not run.ok:
                    failed.append(f"{game} {label}")
            status = "ok" if run.ok else f"FAILED ({run.error})"
            log(f"  {game} {label:>6}: {len(new):3d} calls, {run.seconds:6.2f}s, {run.outcome or '-'}, {status}; cost so far ${spent:.6f}")
        if stopped:
            log(f"Spending limit ${max_cost:.2f} reached: stopping before the next game.")
            break
    return {"records": records, "run_map": run_map, "runs": played, "spent": spent, "stopped": stopped, "failed": failed}


def build_report(result: dict, *, out: Path, date: str, model: str, practice: bool, price_in: float, price_out: float,
                 runs: int, max_cost: float, started: str, compare: dict | None = None, change: str | None = None) -> dict:
    rows, unmatched = stats.to_rows(result["records"], result["run_map"], price_in, price_out)
    summary = stats.summarize(rows, price_in=price_in, price_out=price_out, model=model, date=date)
    out.mkdir(parents=True, exist_ok=True)
    csv_path, md_path, json_path = out / f"cost_report_{date}.csv", out / f"cost_report_{date}.md", out / "summary.json"
    render.write_csv(csv_path, rows)
    render.write_json(json_path, summary)
    meta = {"runs": runs, "max_cost": max_cost, "stopped": result["stopped"], "spent": result["spent"],
            "calls_total": len(result["records"]), "failed_runs": ", ".join(result["failed"]), "unmatched": unmatched,
            "started": started, "finished": datetime.now().isoformat(timespec="seconds"),
            "files": [str(p.relative_to(ROOT)) if p.is_relative_to(ROOT) else str(p) for p in (csv_path, json_path, md_path)]}
    render.write_markdown(md_path, summary=summary, rows=rows, runs=result["runs"], practice=practice, meta=meta,
                          compare=compare, change=change)
    return {"summary": summary, "rows": rows, "unmatched": unmatched, "paths": (csv_path, json_path, md_path)}


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    provider = args.model or ("fake" if setting("LLM_PROVIDER", "fake").lower() == "fake" else "real")
    practice = provider == "fake"
    model = "fake-model" if practice else setting("LLM_MODEL", "unknown")
    price_in = float(setting("PRICE_INPUT_PER_M", "0"))
    price_out = float(setting("PRICE_OUTPUT_PER_M", "0"))
    max_cost = args.max_cost if args.max_cost is not None else float(setting("REPORT_MAX_COST", "2.00"))
    out = args.out or (ROOT / "reports" / ("practice" if practice else ""))
    date = args.date or datetime.now().strftime("%Y-%m-%d")
    compare = json.loads(args.compare.read_text(encoding="utf-8")) if args.compare else None

    print(plan_text(args.games, args.runs, model, practice, max_cost, price_in, price_out))
    if not practice and price_in == 0 and price_out == 0:
        print("Warning: PRICE_INPUT_PER_M and PRICE_OUTPUT_PER_M are not set, so every cost will show as $0.")
    if not args.yes and not confirm():
        print("Stopped: nothing was played.")
        return 1

    started = datetime.now().isoformat(timespec="seconds")
    # ignore_cleanup_errors: a throw-away database still locked for a moment must never cost a finished report.
    with tempfile.TemporaryDirectory(prefix="arcade-report-", ignore_cleanup_errors=True) as tmp:
        services = Services(args.games, Path(tmp), practice)
        missing = services.missing()
        if missing:
            print("Missing Python environment(s): " + "; ".join(missing))
            return 1
        print("Starting the game services...")
        try:
            services.start()
            result = run_games(services, args.games, args.runs, max_cost, price_in, price_out)
        finally:
            services.stop()
    report = build_report(result, out=out, date=date, model=model, practice=practice, price_in=price_in, price_out=price_out,
                          runs=args.runs, max_cost=max_cost, started=started, compare=compare, change=args.change)
    s = report["summary"]
    spent_word = "projected cost (practice model, nothing spent)" if practice else "spent"
    print(f"Done: {len(report['rows'])} calls in the report; {spent_word} ${result['spent']:.6f} incl. warm-ups.")
    print(f"Estimated cost per 100 games ${s['cost_per_100_games']:.6f}, per 1,000 games ${s['cost_per_1000_games']:.6f}")
    for p in report["paths"]:
        print(f"  wrote {p}")
    if result["failed"] or report["unmatched"]:
        print(f"Note: failed runs: {', '.join(result['failed']) or 'none'}; unmatched calls: {report['unmatched']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
