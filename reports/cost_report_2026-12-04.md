# Cost and latency report — 2026-12-04

## Setup

- Model: `gpt-6-luna`; prices from `.env`: input $0.1 and output $0.5 per million tokens
- Runs: 20 measured game(s) per game, after one warm-up game per game that is not counted; spending limit $2.00 (not reached)
- Spent including warm-ups: $0.0502; model calls recorded: 873 (warm-ups included), 831 in the report
- Failed runs: none; calls that could not be matched to a run: 0
- Started 2026-12-04T23:37:35, finished 2026-12-04T23:55:15

Fixed scenarios:

- **Midnight Mansion**: 3 interrogations (streamed), 1 room search, 1 file search, 1 accusation (accuse + confirm)
- **Fridge Wars**: one order of five ingredients (rice, eggs, spinach, garlic, onion), no allergies, wait for the verdict
- **Quiz Showdown**: 5 rounds on Space, always answering option A

## Results per game

### Midnight Mansion

| Column | Value |
|---|---|
| Model calls per game | average **5.00**, maximum **5** |
| Latency per call | average 1.774 s, p50 1.704 s, p95 2.670 s |
| Latency per player action | p50 **1.455 s**, p95 **2.527 s** (140 actions) |
| Latency per whole game | average 8.995 s, p95 10.1 s (first model call to last); wall clock as played: average 9.118 s, p95 10.3 s |
| Tokens per game | input 1066, output 563 (average) |
| Cost per game | average **$0.000388**, most expensive run $0.000447 (mystery run 17) |
| Error and retry rate | errors 0.0%, retried 0.0% of 100 calls |

### Fridge Wars

| Column | Value |
|---|---|
| Model calls per game | average **6.55**, maximum **10** |
| Latency per call | average 2.441 s, p50 2.404 s, p95 3.819 s |
| Latency per player action | p50 **18.5 s**, p95 **26.4 s** (20 actions) |
| Latency per whole game | average 16.7 s, p95 26.1 s (first model call to last); wall clock as played: average 17.1 s, p95 26.5 s |
| Tokens per game | input 2221, output 1156 (average) |
| Cost per game | average **$0.000800**, most expensive run $0.001298 (kitchen run 11) |
| Error and retry rate | errors 0.0%, retried 0.0% of 131 calls |

### Quiz Showdown

| Column | Value |
|---|---|
| Model calls per game | average **30.00**, maximum **30** |
| Latency per call | average 1.891 s, p50 1.802 s, p95 2.748 s |
| Latency per player action | p50 **1.487 s**, p95 **5.601 s** (200 actions) |
| Latency per whole game | average 22.0 s, p95 29.8 s (first model call to last); wall clock as played: average 22.0 s, p95 29.9 s |
| Tokens per game | input 3136, output 1766 (average) |
| Cost per game | average **$0.001196**, most expensive run $0.001227 (quiz run 2) |
| Error and retry rate | errors 0.0%, retried 0.0% of 600 calls |

### Whole arcade

| Column | Value |
|---|---|
| Model calls per game | average **13.85**, maximum **30** |
| Latency per call | average 1.963 s, p50 1.874 s, p95 3.105 s |
| Latency per player action | p50 **1.559 s**, p95 **8.979 s** (360 actions) |
| Latency per whole game | average 15.9 s, p95 26.1 s (first model call to last); wall clock as played: average 16.1 s, p95 26.5 s |
| Tokens per game | input 2141, output 1162 (average) |
| Cost per game | average **$0.000795**, most expensive run $0.001298 (kitchen run 11) |
| Error and retry rate | errors 0.0%, retried 0.0% of 831 calls |

### Player-action latency by action

| Action | Count | p50 | p95 |
|---|---|---|---|
| Fridge Wars: cook until verdict | 20 | 18.5 s | 26.4 s |
| Midnight Mansion: accuse | 20 | 0.024 s | 0.031 s |
| Midnight Mansion: confirm accusation | 20 | 0.027 s | 0.037 s |
| Midnight Mansion: interrogate | 60 | 1.679 s | 2.187 s |
| Midnight Mansion: search files | 20 | 1.428 s | 1.790 s |
| Midnight Mansion: search room | 20 | 2.464 s | 3.045 s |
| Quiz Showdown: answer | 100 | 0.005 s | 0.008 s |
| Quiz Showdown: next round | 80 | 4.260 s | 6.411 s |
| Quiz Showdown: start (round 1) | 20 | 4.212 s | 6.656 s |

Streamed interrogations show their first words after p50 1.409 s, p95 1.941 s.

## Estimated cost

- **Per 100 games: $0.0795**; **per 1,000 games: $0.7949** (an even mix of the three games: the average of the three per-game averages)
- Midnight Mansion only: $0.0388 per 100, $0.3880 per 1,000
- Fridge Wars only: $0.0800 per 100, $0.8003 per 1,000
- Quiz Showdown only: $0.1196 per 100, $1.1964 per 1,000

## Which step costs the most

The most expensive step is **Fridge Wars → `recipe`**: 14.4% of all cost (37 calls, 8,501 input and 12,082 output tokens).

| Game | Step | Calls | Input tokens | Output tokens | Cost | Share | p50 latency |
|---|---|---|---|---|---|---|---|
| Fridge Wars | `recipe` | 37 | 8,501 | 12,082 | $0.006891 | 14.4% | 3.230 s |
| Midnight Mansion | `suspect` | 60 | 16,020 | 6,848 | $0.005026 | 10.5% | 1.645 s |
| Quiz Showdown | `host` | 100 | 9,002 | 7,425 | $0.004613 | 9.7% | 2.005 s |
| Quiz Showdown | `question` | 100 | 10,800 | 6,731 | $0.004445 | 9.3% | 1.753 s |
| Quiz Showdown | `answer:joker` | 100 | 10,802 | 6,325 | $0.004243 | 8.9% | 1.878 s |
| Fridge Wars | `verdict` | 37 | 16,532 | 5,170 | $0.004238 | 8.9% | 2.263 s |
| Fridge Wars | `nutrition` | 37 | 15,110 | 5,048 | $0.004035 | 8.5% | 2.283 s |
| Quiz Showdown | `answer:professor` | 100 | 10,702 | 5,259 | $0.003700 | 7.8% | 1.704 s |
| Quiz Showdown | `answer:rookie` | 100 | 11,102 | 5,090 | $0.003655 | 7.7% | 1.791 s |
| Quiz Showdown | `fact` | 100 | 10,302 | 4,485 | $0.003273 | 6.9% | 1.572 s |

## One change to cut cost or latency

Tested on 2026-12-05 (added to this report by hand after the re-run; full re-run in
[variant/cost_report_2026-12-05.md](variant/cost_report_2026-12-05.md), raw rows in its `.csv`):

**Change:** the costliest step is Fridge Wars `recipe`, so the chef was asked for a short recipe (at most 6
one-sentence steps). Re-run: `python report.py --runs 20 --games kitchen --compare reports/summary.json --change "..." --out reports/variant`.

| Fridge Wars, 20 games each | Before | After | Change |
|---|---|---|---|
| Model calls per game | 6.55 | 8.20 | +25.2% |
| Output tokens per `recipe` call | 326.5 | 331.9 | +1.7% |
| Games that needed all 3 cooking attempts | 2 | 9 | |
| Whole game, average | 16.7 s | 26.2 s | +56.2% |
| Cost per game | $0.000800 | $0.000991 | +23.9% |

**Result: the change made Fridge Wars more expensive and slower, so it was reverted.** The model did not write
shorter recipes (output per `recipe` call stayed about 330 tokens), but the critic scored the short-style recipes
lower, so more dishes needed a second or third attempt, and every attempt costs a chef, nutritionist and critic call.
Lesson: in Fridge Wars the number of redos drives cost, not the length of one reply. The next change worth testing
is one that keeps quality while saving calls, for example letting the chef also write the calorie estimate and tip
(one call instead of two per attempt), measured the same way.

## How the numbers are made

- Every model call is recorded inside the services by `shared/logs.py` → `shared/recorder.py` (one JSON line per call) with the token counts **from the model's own reply**; the CSV is those calls, one row each, warm-ups left out
- Each run plays with its own player ID, so each call is matched to its run by the player ID the services record
- `cost_usd` = input tokens × input price + output tokens × output price, per million; every summary number is computed from the CSV rows
- Percentiles: linear interpolation between closest ranks. Game latency: first call's start to last call's end. Player-action latency: the client's own timing from request to complete answer (what the player waits for)
- Error rate: calls whose outcome is not `ok`. Retry rate: calls the model client had to retry (`retries` > 0)
- The harness caps each game's spending on top of the spending limit (HARNESS.md)

Files: `reports\cost_report_2026-12-04.csv`, `reports\summary.json`, `reports\cost_report_2026-12-04.md`
