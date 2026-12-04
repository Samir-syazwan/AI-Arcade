# Cost and latency report — 2026-12-05

## Setup

- Model: `gpt-6-luna`; prices from `.env`: input $0.1 and output $0.5 per million tokens
- Runs: 20 measured game(s) per game, after one warm-up game per game that is not counted; spending limit $2.00 (not reached)
- Spent including warm-ups: $0.0206; model calls recorded: 171 (warm-ups included), 164 in the report
- Failed runs: none; calls that could not be matched to a run: 0
- Started 2026-12-05T00:17:23, finished 2026-12-05T00:26:51

Fixed scenarios:

- **Fridge Wars**: one order of five ingredients (rice, eggs, spinach, garlic, onion), no allergies, wait for the verdict

## Results per game

### Fridge Wars

| Column | Value |
|---|---|
| Model calls per game | average **8.20**, maximum **10** |
| Latency per call | average 3.071 s, p50 2.805 s, p95 4.626 s |
| Latency per player action | p50 **25.3 s**, p95 **37.3 s** (20 actions) |
| Latency per whole game | average 26.2 s, p95 37.0 s (first model call to last); wall clock as played: average 26.5 s, p95 37.3 s |
| Tokens per game | input 2511, output 1480 (average) |
| Cost per game | average **$0.000991**, most expensive run $0.001464 (kitchen run 15) |
| Error and retry rate | errors 0.0%, retried 0.0% of 164 calls |

### Whole arcade

| Column | Value |
|---|---|
| Model calls per game | average **8.20**, maximum **10** |
| Latency per call | average 3.071 s, p50 2.805 s, p95 4.626 s |
| Latency per player action | p50 **25.3 s**, p95 **37.3 s** (20 actions) |
| Latency per whole game | average 26.2 s, p95 37.0 s (first model call to last); wall clock as played: average 26.5 s, p95 37.3 s |
| Tokens per game | input 2511, output 1480 (average) |
| Cost per game | average **$0.000991**, most expensive run $0.001464 (kitchen run 15) |
| Error and retry rate | errors 0.0%, retried 0.0% of 164 calls |

### Player-action latency by action

| Action | Count | p50 | p95 |
|---|---|---|---|
| Fridge Wars: cook until verdict | 20 | 25.3 s | 37.3 s |

## Estimated cost

- **Per 100 games: $0.0991**; **per 1,000 games: $0.9913** (an even mix of the three games: the average of the three per-game averages)
- Fridge Wars only: $0.0991 per 100, $0.9913 per 1,000

## Which step costs the most

The most expensive step is **Fridge Wars → `recipe`**: 46.7% of all cost (48 calls, 12,964 input and 15,929 output tokens).

| Game | Step | Calls | Input tokens | Output tokens | Cost | Share | p50 latency |
|---|---|---|---|---|---|---|---|
| Fridge Wars | `recipe` | 48 | 12,964 | 15,929 | $0.009261 | 46.7% | 3.748 s |
| Fridge Wars | `verdict` | 48 | 17,909 | 6,705 | $0.005143 | 25.9% | 2.778 s |
| Fridge Wars | `nutrition` | 48 | 15,064 | 6,133 | $0.004573 | 23.1% | 2.680 s |
| Fridge Wars | `pantry` | 20 | 4,280 | 843 | $0.000849 | 4.3% | 1.781 s |

## One change to cut cost or latency

Change tested: Fridge Wars chef asked for a short recipe (at most 6 one-sentence steps)

Re-run with the change against the previous summary (`--compare`):

| Game | Measure | Before | After | Change |
|---|---|---|---|---|
| Fridge Wars | calls per game | 6.55 | 8.20 | +25.2% |
| Fridge Wars | call p50 | 2.404 s | 2.805 s | +16.7% |
| Fridge Wars | game latency | 16.7 s | 26.2 s | +56.2% |
| Fridge Wars | input tokens per game | 2221 | 2511 | +13.0% |
| Fridge Wars | output tokens per game | 1156 | 1480 | +28.0% |
| Fridge Wars | cost per game | $0.000800 | $0.000991 | +23.9% |

## How the numbers are made

- Every model call is recorded inside the services by `shared/logs.py` → `shared/recorder.py` (one JSON line per call) with the token counts **from the model's own reply**; the CSV is those calls, one row each, warm-ups left out
- Each run plays with its own player ID, so each call is matched to its run by the player ID the services record
- `cost_usd` = input tokens × input price + output tokens × output price, per million; every summary number is computed from the CSV rows
- Percentiles: linear interpolation between closest ranks. Game latency: first call's start to last call's end. Player-action latency: the client's own timing from request to complete answer (what the player waits for)
- Error rate: calls whose outcome is not `ok`. Retry rate: calls the model client had to retry (`retries` > 0)
- The harness caps each game's spending on top of the spending limit (HARNESS.md)

Files: `reports\variant\cost_report_2026-12-05.csv`, `reports\variant\summary.json`, `reports\variant\cost_report_2026-12-05.md`
