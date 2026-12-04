"""Read the JSON logs, print the production numbers, raise alerts (brief section 9).

    python scripts/monitor.py                     # last 24 h of LOG_DIR (default ./logs); exit 1 on any alert
    python scripts/monitor.py --hours 168 --json  # a week, as JSON (for a dashboard or a cron mail)
    python scripts/monitor.py prune               # delete logs and traces past their retention

What it reports, per game and model where it applies:
  * log lines per service and level (a jump in ERROR lines is an alert)
  * gateway requests: count, 5xx rate, p50 / p95 latency
  * model calls: count, outcomes (ok / timeout / error), error rate, retries, p50 / p95 latency,
    input / output tokens, cost; cost per UTC day
  * attacks and safety: rejected requests by reason, flagged inputs, replaced outputs, refused
    dishes, rate limits, budget stops, calls that bypassed the gateway (403 inside a game service)

Alert thresholds come from the environment / .env (defaults in brackets):
  ALERT_MODEL_P95_MS [15000]   p95 latency of one model call, per game
  ALERT_REQUEST_P95_MS [10000] p95 latency of gateway requests (streams and polls included)
  ALERT_ERROR_RATE [0.05]      share of failed model calls, or of gateway 5xx, per game
  ALERT_DAILY_COST_USD [5.00]  model spend in one UTC day
  ALERT_ERROR_LINES [20]       ERROR log lines in the window
  ALERT_FORBIDDEN [1]          game-service calls refused for a missing/wrong internal secret
Percentiles use linear interpolation, the same as report.py.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from shared.arcade import setting  # noqa: E402  (loads .env; real environment variables win)

DEFAULTS = {
    "ALERT_MODEL_P95_MS": 15000.0,
    "ALERT_REQUEST_P95_MS": 10000.0,
    "ALERT_ERROR_RATE": 0.05,
    "ALERT_DAILY_COST_USD": 5.0,
    "ALERT_ERROR_LINES": 20.0,
    "ALERT_FORBIDDEN": 1.0,
}
MIN_CALLS_FOR_RATE = 20  # an error rate over fewer calls is noise, not an alert
SAFETY_EVENTS = {"input_flagged", "output_replaced", "output_rejected", "question_rejected", "rate_limited",
                 "daily_budget_exhausted", "budget_exceeded", "result_rejected", "result_owner_mismatch",
                 "game_refused_gateway"}


def thresholds() -> dict[str, float]:
    out = {}
    for name, default in DEFAULTS.items():
        try:
            out[name] = float(setting(name, "") or default)
        except ValueError:
            out[name] = default
    return out


def percentile(values: list[float], p: float) -> float | None:
    if not values:
        return None
    v = sorted(values)
    k = (len(v) - 1) * p / 100
    lo = int(k)
    hi = min(lo + 1, len(v) - 1)
    return v[lo] + (v[hi] - v[lo]) * (k - lo)


def parse_time(text: str) -> datetime | None:
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        return None


def read_lines(folder: Path, since: datetime | None) -> list[dict]:
    """Every JSON log line in ``folder`` (current and rotated files) at or after ``since``."""
    out = []
    for f in sorted(folder.glob("*.log*")):
        try:
            with f.open(encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    line = line.strip()
                    if not line.startswith("{"):
                        continue
                    try:
                        e = json.loads(line)
                    except ValueError:
                        continue
                    t = parse_time(e.get("time", ""))
                    if t is None or (since and t < since):
                        continue
                    e["_t"] = t
                    out.append(e)
        except OSError:
            continue
    return out


def summarize(lines: list[dict]) -> dict:
    levels: dict[str, Counter] = defaultdict(Counter)
    req_latency: list[float] = []
    req_total, req_5xx = 0, 0
    calls: dict[str, dict] = {}
    cost_by_day: Counter = Counter()
    rejected: Counter = Counter()
    safety: Counter = Counter()
    refused_for_allergy = 0
    for e in lines:
        levels[e.get("service", "?")][e.get("level", "?")] += 1
        ev = e.get("event")
        if ev == "request" and e.get("service") == "gateway":
            req_total += 1
            req_5xx += int(e.get("status", 0) or 0) >= 500
            if isinstance(e.get("latency_ms"), (int, float)):
                req_latency.append(float(e["latency_ms"]))
        elif ev == "model_call":
            key = f"{e.get('game', '?')} / {e.get('model', '?')}"
            c = calls.setdefault(key, {"calls": 0, "outcomes": Counter(), "retries": 0, "latency": [],
                                       "input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0, "game": e.get("game")})
            c["calls"] += 1
            c["outcomes"][e.get("outcome", "?")] += 1
            c["retries"] += int(e.get("retries", 0) or 0)
            c["latency"].append(float(e.get("latency_ms", 0) or 0))
            c["input_tokens"] += int(e.get("input_tokens", 0) or 0)
            c["output_tokens"] += int(e.get("output_tokens", 0) or 0)
            cost = float(e.get("cost", 0) or 0)
            c["cost_usd"] += cost
            cost_by_day[e["_t"].date().isoformat()] += cost
        elif ev == "request_rejected":
            rejected[f"{e.get('service', '?')}:{e.get('reason', '?')}"] += 1
        elif ev == "decision" and e.get("decision") == "refuse" and e.get("allergy_hits"):
            refused_for_allergy += 1
        if ev in SAFETY_EVENTS:
            safety[ev] += 1
    model = {}
    for key, c in sorted(calls.items()):
        failed = c["calls"] - c["outcomes"].get("ok", 0)
        model[key] = {
            "game": c["game"], "calls": c["calls"], "outcomes": dict(c["outcomes"]),
            "error_rate": round(failed / c["calls"], 4) if c["calls"] else 0.0,
            "retries": c["retries"],
            "p50_ms": percentile(c["latency"], 50), "p95_ms": percentile(c["latency"], 95),
            "input_tokens": c["input_tokens"], "output_tokens": c["output_tokens"],
            "cost_usd": round(c["cost_usd"], 6),
        }
    forbidden = sum(n for k, n in rejected.items() if k.endswith(":forbidden") and not k.startswith("gateway:"))
    return {
        "lines": sum(sum(c.values()) for c in levels.values()),
        "levels": {s: dict(c) for s, c in sorted(levels.items())},
        "requests": {"count": req_total, "error_rate": round(req_5xx / req_total, 4) if req_total else 0.0,
                     "p50_ms": percentile(req_latency, 50), "p95_ms": percentile(req_latency, 95)},
        "model_calls": model,
        "cost_by_day": {d: round(v, 6) for d, v in sorted(cost_by_day.items())},
        "rejected": dict(rejected.most_common()),
        "safety": {**dict(safety), "dish_refused_for_allergy": refused_for_allergy, "service_forbidden": forbidden},
    }


def alerts(summary: dict, limits: dict[str, float]) -> list[str]:
    out = []
    for key, m in summary["model_calls"].items():
        if m["p95_ms"] is not None and m["p95_ms"] > limits["ALERT_MODEL_P95_MS"]:
            out.append(f"model p95 {m['p95_ms']:.0f} ms over {limits['ALERT_MODEL_P95_MS']:.0f} ms ({key})")
        if m["calls"] >= MIN_CALLS_FOR_RATE and m["error_rate"] > limits["ALERT_ERROR_RATE"]:
            out.append(f"model error rate {m['error_rate']:.1%} over {limits['ALERT_ERROR_RATE']:.0%} ({key})")
    r = summary["requests"]
    if r["p95_ms"] is not None and r["p95_ms"] > limits["ALERT_REQUEST_P95_MS"]:
        out.append(f"gateway p95 {r['p95_ms']:.0f} ms over {limits['ALERT_REQUEST_P95_MS']:.0f} ms")
    if r["count"] >= MIN_CALLS_FOR_RATE and r["error_rate"] > limits["ALERT_ERROR_RATE"]:
        out.append(f"gateway 5xx rate {r['error_rate']:.1%} over {limits['ALERT_ERROR_RATE']:.0%}")
    for day, cost in summary["cost_by_day"].items():
        if cost > limits["ALERT_DAILY_COST_USD"]:
            out.append(f"model spend ${cost:.2f} on {day} over ${limits['ALERT_DAILY_COST_USD']:.2f}")
    errors = sum(c.get("ERROR", 0) + c.get("CRITICAL", 0) for c in summary["levels"].values())
    if errors > limits["ALERT_ERROR_LINES"]:
        out.append(f"{errors} ERROR log lines over {limits['ALERT_ERROR_LINES']:.0f}")
    if summary["safety"]["service_forbidden"] >= limits["ALERT_FORBIDDEN"]:
        out.append(f"{summary['safety']['service_forbidden']} game-service call(s) without the internal secret "
                   "(something bypassed the gateway)")
    return out


def fmt_ms(v: float | None) -> str:
    return "-" if v is None else f"{v:.0f}"


def print_report(summary: dict, found: list[str], hours: float, folder: Path) -> None:
    print(f"Logs: {folder}  (last {hours:g} h, {summary['lines']} lines)")
    print("\nLines per level:")
    for service, c in summary["levels"].items():
        print(f"  {service:<9} " + "  ".join(f"{k} {v}" for k, v in sorted(c.items())))
    r = summary["requests"]
    print(f"\nGateway requests: {r['count']}  5xx {r['error_rate']:.1%}  p50 {fmt_ms(r['p50_ms'])} ms  p95 {fmt_ms(r['p95_ms'])} ms")
    print("\nModel calls:")
    print(f"  {'game / model':<28} {'calls':>6} {'err%':>6} {'p50ms':>7} {'p95ms':>7} {'in tok':>9} {'out tok':>8} {'cost $':>9}")
    for key, m in summary["model_calls"].items():
        print(f"  {key:<28} {m['calls']:>6} {m['error_rate'] * 100:>5.1f}% {fmt_ms(m['p50_ms']):>7} {fmt_ms(m['p95_ms']):>7}"
              f" {m['input_tokens']:>9} {m['output_tokens']:>8} {m['cost_usd']:>9.4f}")
    if summary["cost_by_day"]:
        print("\nCost per day: " + ", ".join(f"{d} ${c:.4f}" for d, c in summary["cost_by_day"].items()))
    if summary["rejected"]:
        print("\nRejected requests: " + ", ".join(f"{k} {v}" for k, v in list(summary["rejected"].items())[:12]))
    s = {k: v for k, v in summary["safety"].items() if v}
    if s:
        print("Safety events: " + ", ".join(f"{k} {v}" for k, v in s.items()))
    print("\nALERTS:" if found else "\nNo alerts.")
    for a in found:
        print(f"  ! {a}")


def prune(log_folder: Path, now: float | None = None) -> dict:
    """Delete rotated log files and trace files past their retention."""
    from harness import guard
    from shared.logs import retention_days

    now = now if now is not None else time.time()
    log_days = retention_days("LOG_RETENTION_DAYS")
    removed_logs = 0
    if log_folder.exists():
        for f in log_folder.glob("*.log.*"):  # rotated files only; the live file rotates itself
            try:
                if f.stat().st_mtime < now - log_days * 86400:
                    f.unlink()
                    removed_logs += 1
            except OSError:
                pass
    trace_dir = Path(os.environ.get("TRACE_DIR", "") or setting("TRACE_DIR", "") or ROOT / "traces")
    removed_traces = guard.prune_traces(retention_days("TRACE_RETENTION_DAYS"), trace_dir, now)
    return {"logs_removed": removed_logs, "traces_removed": removed_traces,
            "log_retention_days": log_days, "trace_retention_days": retention_days("TRACE_RETENTION_DAYS")}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Production numbers and alerts from the JSON logs.")
    p.add_argument("command", nargs="?", choices=["report", "prune"], default="report")
    p.add_argument("--logs", type=Path, default=None, help="log folder (default LOG_DIR or ./logs)")
    p.add_argument("--hours", type=float, default=24.0, help="window to read (default 24)")
    p.add_argument("--json", action="store_true", help="print JSON instead of text")
    args = p.parse_args(argv)
    folder = args.logs or Path(setting("LOG_DIR", "") or ROOT / "logs")
    if args.command == "prune":
        result = prune(folder)
        print(json.dumps(result) if args.json else
              f"Removed {result['logs_removed']} old log file(s) and {result['traces_removed']} trace file(s).")
        return 0
    since = datetime.now(timezone.utc) - timedelta(hours=args.hours)
    summary = summarize(read_lines(folder, since))
    found = alerts(summary, thresholds())
    if args.json:
        print(json.dumps({**summary, "alerts": found, "hours": args.hours}, indent=2, default=str))
    else:
        print_report(summary, found, args.hours, folder)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
