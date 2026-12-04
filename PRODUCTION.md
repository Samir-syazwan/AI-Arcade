# Production: evaluation, monitoring, logs, costs and release

This page answers brief section 9. For each item it says what we would watch before real players
arrive, what raises an alert, what is logged, and what is never logged. Each item is marked:

- **Built** means it exists in this repository and has a test.
- **Plan** means it needs a hosted service we do not run locally (a dashboard, a paging tool or a
  trace store). The plan names how to do it.

## 1. Evaluation strategy (brief 9.1)

| Item | How | Status |
|---|---|---|
| Run the eval harness in CI on every change | `.github/workflows/ci.yml` runs on every push and pull request: <ul><li>all Python and frontend tests</li><li>the live service tests</li><li>`python evals/run.py --model fake`</li><li>dependency audits</li></ul>Any failure fails the build. | Built. The workflow file is written but has not run yet, because this folder is not a git repository yet. |
| Safety cases are release blockers | 32 safety cases: <ul><li>every `attack` case</li><li>allergy cases marked `"safety": true`</li></ul>They must pass 100 % of cases, and every one of the 3 repeats. Normal and edge cases need ≥ 90 %. Details are in `evals/README.md`. | Built. 43 harness tests plus a practice run in which all 3 games pass. |
| Re-run evals when the model version changes | Run `python evals/run.py --model real --judge` after any change to `LLM_MODEL`, a prompt or a provider. The result goes to `evals/results/<date>-real.json` and is compared with the previous real run: rates per kind, plus cases now failing or now passing. | Built. A paid run needs the owner's approval; none has been run yet. |
| Sample live games for review | Each week, pick 20 random traces: `traces/<game>/*.jsonl`, or the trace store in production. Compare each against the rubric in `evals/graders.py`. Every bad game becomes a new case in `evals/cases/<game>.json`, so the CI gate catches it next time. | Plan. A process, using the trace files that already exist. |
| Player feedback (optional) | A thumbs up or down at the end of a game, sent with the `game_ref` (the trace ID) and logged as `event=feedback`. | Plan. Not built. |

## 2. Monitoring strategy (brief 9.2)

Every model call goes through one door: `shared/logs.timed_model_call`. It writes one
`model_call` log line with:

- `game`, `game_id`, `step` and `player_id`
- `model`, `input_tokens` and `output_tokens`
- `latency_ms`, `cost` (from `PRICE_INPUT_PER_M` and `PRICE_OUTPUT_PER_M`), `outcome` and `retries`

The same call is also charged to the harness budget of its game, job or round.

`python scripts/monitor.py` reads the JSON logs and prints the dashboard numbers. With `--json`
it prints them for a real dashboard. It exits 1 when any alert fires, so a scheduled job (cron
or a CI schedule) can turn that into an email or a page.

| Dashboard number | Source | Split by |
|---|---|---|
| p50 and p95 latency of model calls | `model_call.latency_ms`, linear-interpolation percentiles (same method as `report.py`) | game and model |
| p50 and p95 latency of player requests | gateway `request.latency_ms` (first byte to last byte, streams included) | whole arcade |
| Error rate | `model_call.outcome` other than `ok`; gateway `status` ≥ 500 | game and model |
| Tokens and cost | `input_tokens`, `output_tokens` and `cost` summed | game and model, plus per UTC day |
| Log lines per level | `level` on every line | service |
| Attacks and safety | `request_rejected` by reason, plus: <ul><li>`input_flagged`</li><li>`output_replaced` and `output_rejected`</li><li>`decision=refuse` with `allergy_hits`</li><li>`rate_limited` and `budget_exceeded`</li><li>403 inside a game service</li></ul> | service and reason |
| Cost per game (estimate) | `python report.py --runs 20` (section 7 report) | game |

In production the same lines would be shipped to a log store and charted there, for example
Loki with Grafana, or a hosted equivalent. `scripts/monitor.py` holds the reference numbers and
thresholds. **Plan:** the hosted dashboard itself.

## 3. Logging rules (brief 9.3)

Every service writes **one JSON object per line** to stdout, and to `LOG_DIR/<service>.log` when
`LOG_DIR` is set. The services are the gateway, mystery, kitchen and quiz.

| Field | Example | Where it comes from |
|---|---|---|
| `time`, `service`, `level` | `2026-12-04T07:02:36.738Z`, `kitchen`, `INFO` | `shared/logs.log_event` |
| `request_id` (the same in every service for one click) | `req_12d76648539a42fa` | Nuxt or the gateway creates it. The gateway forwards it as `x-request-id`, and each service middleware sets it for the request. Kitchen background jobs carry it explicitly. Tested end to end (gateway → mystery → `model_call`). |
| `player_id` (the public Game ID, never an email) | `TQ-AB12CD34` | gateway session, passed on as `x-player-id` |
| `game`, `game_id` | `quiz`, `3f9c…:r2` | service; `game_id` on model calls comes from the harness scope (game, job or round) |
| `step`, `event` | `recipe`, `model_call`; `allergy_check` → `decision` | the calling code |
| `model`, `input_tokens`, `output_tokens`, `latency_ms`, `cost` | `gpt-…`, `412`, `96`, `1830`, `0.0004` | `timed_model_call`, using the provider's own token counts |
| `outcome` | `ok`, `timeout`, `error`, `retry`, plus `reason` on rejections | `timed_model_call`, `request_rejected` |

**Always logged** (they show attacks):

- every rejected request, with its `reason` and `status`. This covers validation, unknown
  suspect, blocked ingredients, bad topic, a duplicate answer, a missing internal secret, a bad
  origin and rate limits.
- every failed safety check, mirrored from the trace by `harness/guard.py` `LOGGED_EVENTS`:
  - `input_flagged`
  - `output_replaced` and `output_rejected`
  - `question_rejected` and `fallback_used`
  - `decision=refuse`
- every budget stop.

**Never logged.** The test `shared/tests/test_production.py` plants each of these and checks that
it does not appear.

| Never | How it is kept out |
|---|---|
| Passwords and password hashes | Never passed to `log_event`. A field whose name contains `password`, `hash` or `secret` is replaced with `[redacted]`. |
| Session tokens, JWTs, cookies, `Authorization` headers | Same field-name redaction (`token`, `cookie`, `authorization`). Middleware logs only method, path, status and latency. |
| API keys and the internal service secret | Name redaction (`api_key`, `secret`). The services never log their settings. |
| Hidden game answers (killer, weapon, quiz key) | `solution`, `killer` and `answer_key` field names are redacted. Trace fields `correct`, `key` and `answer` are dropped before anything is mirrored to the log. `solution.json` is read only by `case.judge`. |
| Private player information | No email in any log line; only the public Game ID. The gateway logs the client **network** (IPv4 /24, IPv6 /48), not the full IP. |
| Full prompts and replies in ordinary logs | Not written by any log call. Values are cut at 300 characters. Traces drop `prompt`, `text`, `question` and `reply` fields. |

**Rotation and retention (built):**

- Log files rotate at midnight. `LOG_RETENTION_DAYS` old files are kept (default 7).
- At every service start, trace files older than `TRACE_RETENTION_DAYS` (default 7) are deleted.
- `python scripts/monitor.py prune` does both on demand, for a daily cron job.

## 4. Alert thresholds

Alerts come from `scripts/monitor.py`, over the last 24 hours by default. Every threshold is a
setting in `.env`; see `.env.example`.

| Alert | Default | Why this number |
|---|---|---|
| p95 latency of one model call, per game | 15 000 ms (`ALERT_MODEL_P95_MS`) | The call timeout is 30 s (`LLM_TIMEOUT_SECONDS`). A p95 at half the timeout means players already wait too long and timeouts are close. |
| p95 latency of gateway requests | 10 000 ms (`ALERT_REQUEST_P95_MS`) | A player action, a streamed answer included, should finish well inside the gateway's 60 s game timeout. |
| Model error rate (timeout or error), per game | 5 % (`ALERT_ERROR_RATE`), when there are at least 20 calls | One retry is already built in, so a sustained 5 % means the provider is degraded. Under 20 calls the rate is noise. |
| Gateway 5xx rate | 5 % (`ALERT_ERROR_RATE`), when there are at least 20 requests | Same reasoning, seen by players. |
| Daily model spend | $5.00 per UTC day (`ALERT_DAILY_COST_USD`) | Well above normal play for a class arcade, well below a painful invoice. Tune it from the real cost report. |
| ERROR log lines | more than 20 in the window (`ALERT_ERROR_LINES`) | "A jump in errors is an alert" (brief 9.3). Unhandled errors are logged as ERROR. |
| Game-service call without the internal secret | 1 or more (`ALERT_FORBIDDEN`) | The game services sit behind the gateway; any 403 there means something tried to bypass it. |

Watched but not paged: replaced outputs, flagged inputs, allergy refusals and rate limits. A
spike in any of these is reviewed in the weekly sample (section 1).

## 5. Cost controls

| Control | Where | Default |
|---|---|---|
| Budget per game, job or round (calls, tokens, dollars), checked **before** every call | `harness/guard.py` `Budget` + `timed_model_call` | mystery 20 000 tokens / $0.05 per game; kitchen 20 calls, 40 000 tokens, $0.05 per job; quiz 18 calls and 15 000 tokens per round, 60 000 tokens and $0.05 per game (all settable in `.env`) |
| Budget per player per day | gateway `DAILY_MODEL_ACTIONS` | 300 model-backed actions per player per day, then `daily_budget_exhausted` |
| Rate limits per player | gateway `LIMITS` | 30 actions per minute, 10 new games per hour, 120 polls per minute (`429` with `Retry-After`) |
| Budget per month | Plan: a hard spending limit set in the model provider's console, plus the daily-cost alert above. The arcade has no organisation-wide counter of its own. | — |
| Timeouts and retries with a cap | `LLM_TIMEOUT_SECONDS` (30) in every game. One retry: <ul><li>mystery: `LLM_MAX_RETRIES`, default 1</li><li>quiz: client `max_retries=1`</li><li>kitchen: one retry for a wrong output shape only</li></ul>Gateway game timeout 60 s. | A slow model gives a friendly "try again", and the game state is left unchanged. |
| Paid runs need a person | `report.py` and `evals/run.py --model real` show the expected calls and ask first. Both stop at `REPORT_MAX_COST` / `EVAL_MAX_COST` (default $2.00). | — |
| Re-run the 20-game report after every model or prompt change | `python report.py --runs 20` | It keeps the cost per 100 and per 1,000 games honest. |

## 6. Trace management

| Item | How |
|---|---|
| What a trace holds | One trace per mystery game, kitchen job or quiz round (`harness/guard.py` `Trace`). It holds step names, counts, codes, timings, token usage, cost and decisions. It holds **no** prompt or reply text, player text, answer key or secret: those fields are dropped by name, and values are cut to 120 characters. |
| Where | In memory (the last 500 units). With `TRACE_DIR` set, also `TRACE_DIR/<game>/<unit>.jsonl`. |
| Redaction | Built in, as above. Tested in `harness/tests/test_guard.py` and `shared/tests/test_production.py`. |
| Retention | `TRACE_RETENTION_DAYS` (default 7). Old files are deleted at service start and by `scripts/monitor.py prune`. |
| Restricted access | Trace folders are created owner-only (`0700`) on Linux and macOS. On Windows, keep `TRACE_DIR` inside the developer's profile. Traces are never served over HTTP; no route reads them. In production, put traces in a self-hosted Langfuse or Arize Phoenix project that only developers can open. |
| Full prompts for debugging | Plan: send full prompts and replies only to that trace store, never to logs. Use the same short retention and developer-only access. Not enabled here, so prompts exist only in memory during a call. |

## 7. Release requirements

A release, for example a tag or a deploy, needs **all** of these:

1. CI is green (`.github/workflows/ci.yml`). That means:
   - unit, service and live tests
   - `python evals/run.py --model fake` exits 0 (safety 100 %, normal and edge ≥ 90 %, every repeat)
   - `pip-audit` and `npm audit` show no known vulnerabilities
2. For any change to a model, prompt or provider: a real-model eval run
   (`python evals/run.py --model real --judge`) passes, and its comparison shows no case that is
   newly failing. The owner approves this run because it is paid.
3. For any change to a model or prompt: `python report.py --runs 20` is re-run, and the cost per
   1,000 games is still within budget.
4. No secret is in the repository: `.env` stays ignored, and `.env.example` has keys only.
5. `scripts/monitor.py` shows no open alerts for the current deploy before the next one goes out.

## 8. Current state (honest)

| Item | State |
|---|---|
| Structured logs in all four services, the same request ID end to end, the never-log rules | Built and tested |
| Rejected inputs and failed safety checks in the log | Built and tested |
| Rotation and retention (logs and traces) | Built and tested |
| Monitoring numbers and alerts | Built and tested (`scripts/monitor.py`) |
| CI workflow | Written. It has never run, because this folder is not a git repository with a remote yet |
| Hosted dashboard, paging, trace store, monthly provider limit, player feedback | Plan only |
| Real-model eval and cost numbers | Waiting for the owner's approval (paid) |
