# Developing AI Arcade

This is the developer build: the gateway, three game services, the Nuxt 4 site, PostgreSQL, Redis and Mailpit. You
can run it in Docker (one command) or natively for faster editing. For how the parts fit together, see
[ARCHITECTURE.md](ARCHITECTURE.md).

## 1. Prerequisites

| Tool | Version | Needed for |
|---|---|---|
| Docker Desktop (Windows/macOS) or Docker Engine + Compose v2 (Linux) | Compose v2.20+ | The Docker build (`docker compose up --wait`). Tested on Docker 29.9.2 |
| Python | **3.14** (gateway, mystery, tests, eval and report tools) and **3.13** (kitchen and quiz: CrewAI and Google ADK) | Native runs and tests |
| Node.js | 26 (the version the Docker image uses) with npm | The Nuxt site, natively |
| Git | any recent | Cloning, branches, pull requests |

You need **no API key**: everything runs on the free practice model by default (`LLM_PROVIDER=fake`).

## 2. Environment setup

```powershell
git clone <repository-url> AI-Arcade
cd AI-Arcade
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
```

```bash
git clone <repository-url> AI-Arcade && cd AI-Arcade
./scripts/setup.sh
```

`setup` does one of two things:

- **No `.env` yet:** copies `.env.example` to `.env`, fills `JWT_SECRET`, `INTERNAL_SECRET` and `POSTGRES_PASSWORD`
  with fresh random values, and sets `LLM_PROVIDER=fake`. Values go into `.env` only and are never printed.
- **`.env` already exists:** it is never edited. Setup lists any settings that are missing or invalid, by name only.

Every setting is described in `.env.example`. These are the ones you are most likely to change:

| Setting | What it does |
|---|---|
| `LLM_PROVIDER` | `fake` (practice model, free), a vendor (`openai`, `anthropic`, `gemini`, `groq`, `mistral`, `deepseek`, `openrouter`, `ollama`, `compatible`), or `real` (vendor worked out from the model name or base URL) |
| `LLM_MODEL`, `LLM_API_KEY`, `LLM_BASE_URL` | The real model. `LLM_BASE_URL` is optional: each vendor's endpoint is built in (`shared/model_providers.py`); set it for a proxy, LM Studio, vLLM or another server (`compatible`). No key is needed for `ollama` on this computer |
| `PRICE_INPUT_PER_M`, `PRICE_OUTPUT_PER_M` | Prices in USD per million tokens, used by the cost report and the budgets |
| `FRONTEND_PORT` | Host port of the site in Docker (default 3100) |
| `ALLOWED_ORIGINS`, `SITE_URL` | Must match the address you open the site at, for example `http://localhost:3100` |
| `COOKIE_SECURE` | `true` when the site is served over HTTPS |
| `REPORT_MAX_COST`, `EVAL_MAX_COST` | Spending limits for the report and the evals on a real model (default $2.00 each) |

> **Never commit `.env`.** It is in `.gitignore`. Real model runs cost money: run them only when you mean to.

## 3. Folder structure

```text
AI-Arcade/
├── arcade.json              Endpoint map read by the course's automatic checker
├── docker-compose.yml       The developer build: 8 containers, 3 networks
├── docker/                  python.Dockerfile (gateway + games), frontend.Dockerfile (Nuxt)
├── .env.example             Every setting, names and safe defaults only
├── shared/                  Used by every Python service: settings (arcade.py), practice model (fake_model.py),
│                            JSON logs + the one door for model calls (logs.py), call recorder (recorder.py)
├── harness/                 guard.py: input cleaning, untrusted-text wrapping, budgets, traces
├── gateway/                 FastAPI: accounts, JWT, rate limits, proxy to games, results, leaderboards
│   ├── auth_routes.py         /api/auth/*, /api/me*
│   ├── game_routes.py         /api/games/{game}/..., /api/leaderboard/{game}
│   ├── proxy.py               per-game allow-list, forwarding, error shape
│   ├── results.py             validating and ranking finished games
│   ├── accounts.py, security.py, limits.py, mailer.py, db.py, middleware.py, errors.py, config.py
│   └── tests/
├── services/
│   ├── mystery/             Midnight Mansion (LangChain + LangGraph), data/ = case, case files, sealed solution
│   ├── kitchen/             Fridge Wars (CrewAI Flow): rules.py, crew.py, flow.py, jobs.py
│   └── quiz/                Quiz Showdown (Google ADK): rules.py, engine.py, quiz_agents/
│                            Each service: main.py (FastAPI), llm.py (model adapter), requirements.txt, tests/
├── frontend/                Nuxt 4 site
│   ├── app/pages/             login, forgot/reset password, lobby, account, games/{mystery,kitchen,quiz}, leaderboards
│   ├── app/composables/       useApi, useSession, useMystery, useKitchen, useQuiz, useLeaderboard
│   ├── app/three/             3D scenes (three.js), built from shapes in code
│   ├── server/api/[...path].ts  the browser's only route to the gateway (allow-list in server/utils/gateway.ts)
│   └── tests/                 vitest
├── evals/                   Evaluation harness: run.py, cases/<game>.json, graders.py, results/
├── report.py, reporting/    Cost and latency report (reports/cost_report_<date>.*, reports/summary.json)
├── player/                  Player build: launcher.py, build.py, README-PLAYER.txt
├── scripts/                 setup / start / stop / test (.ps1 + .sh), dev.ps1 (native), docker_smoke.py,
│                            check_arcade_json.py, monitor.py, make_dev_cert.py
├── .github/workflows/       ci.yml (tests on every push/PR), release.yml (player bundles on a v* tag)
└── HARNESS.md, SECURITY.md, PRODUCTION.md, ARCHITECTURE.md, TASKS.md
```

Not in the repository: `.env`, `runtime/`, `logs/`, `traces/`, `data/`, virtual environments, `node_modules/`,
`dist/` and practice reports.

## 4. Dependency installation

**Docker build:** nothing to install. The images install pinned dependencies when they are built.

**Native (for tests and fast editing):** one environment for the core, one each for kitchen and quiz. Their
framework dependencies conflict, which is why each game is its own service.

```powershell
# core: gateway, mystery, shared, harness, evals, reporting (Python 3.14)
py -3.14 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r gateway\requirements.txt -r services\mystery\requirements.txt

# kitchen and quiz (Python 3.13), each in its own .venv inside the service folder
py -3.13 -m venv services\kitchen\.venv
services\kitchen\.venv\Scripts\python -m pip install -r services\kitchen\requirements.txt
py -3.13 -m venv services\quiz\.venv
services\quiz\.venv\Scripts\python -m pip install -r services\quiz\requirements.txt

# site
cd frontend; npm ci; cd ..
```

```bash
python3.14 -m venv .venv && . .venv/bin/activate
python -m pip install -r gateway/requirements.txt -r services/mystery/requirements.txt
for s in kitchen quiz; do python3.13 -m venv services/$s/.venv; services/$s/.venv/bin/python -m pip install -r services/$s/requirements.txt; done
(cd frontend && npm ci)
```

Every version is pinned exactly. To change a dependency, change its pin, run the tests and the audits (section 6),
and say why in the pull request.

## 5. Startup commands

### Docker (the normal way)

```powershell
powershell -ExecutionPolicy Bypass -File scripts\start.ps1
```

```bash
./scripts/start.sh
```

Both run `docker compose up -d --build --wait`. When all 8 containers are healthy:

| Address | What |
|---|---|
| http://localhost:3100 | The arcade (Nuxt site). Only this and Mailpit are published, both on 127.0.0.1 |
| http://localhost:8025 | Mailpit inbox: password-reset mails land here |

The gateway, the games, PostgreSQL and Redis publish no ports. They are reachable only inside the Docker networks.
Data lives in named volumes and is kept across restarts.

### Native (Windows, for editing)

```powershell
powershell -ExecutionPolicy Bypass -File scripts\dev.ps1            # practice model, SQLite under runtime\dev
powershell -ExecutionPolicy Bypass -File scripts\dev.ps1 -RealModel # LLM settings from .env: PAID calls
```

This opens one window per part:

| Part | Address |
|---|---|
| Gateway | 127.0.0.1:8300 |
| mystery | 127.0.0.1:8301 |
| kitchen | 127.0.0.1:8302 |
| quiz | 127.0.0.1:8303 |
| Nuxt dev site | http://localhost:3100 (open it as `localhost`) |

It uses a fresh internal secret for the run and never edits `.env`. On Linux and macOS, use Docker, or run the uvicorn
commands from `scripts/dev.ps1` by hand with the same settings.

**Password-reset mail in native mode.** `dev.ps1` sends reset mails to a local Mailpit when one listens on port
1025 (inbox: http://localhost:8025); otherwise they stay in memory and cannot be opened. Start Mailpit once with
`docker run -d --name arcade-mailpit --restart unless-stopped -p 127.0.0.1:1025:1025 -p 127.0.0.1:8025:8025 axllent/mailpit:v1.27`,
then start `dev.ps1`. (The Docker build has its own Mailpit; stop `arcade-mailpit` first if you use it, since both use 8025.)

**Rate limits when you start the gateway by hand.** With `RATE_LIMIT_BACKEND=redis` the gateway needs a Redis
at `REDIS_URL`. The arcade's Docker Redis publishes no port, so `redis://127.0.0.1:6379` reaches whatever else owns
6379 on your machine. If that is another program's Redis with a password (for example a Langfuse stack), every
limited request answers 503 `limits_unavailable` and the log shows `rate_limit_backend_error` with a hint. Fix it
with `RATE_LIMIT_BACKEND=memory` (correct for one gateway process), or run a separate Redis for the arcade on a free
port and point `REDIS_URL` at it. The gateway never skips the limits when Redis fails.

### Player build, from source

```powershell
python player\launcher.py --dev       # first run opens the setup page
```

## 6. Testing commands

Run everything at once (unit, service and live tests, plus the eval gate; practice model, free):

```powershell
powershell -ExecutionPolicy Bypass -File scripts\test.ps1          # add -Docker to also smoke-test the Docker build
```

```bash
./scripts/test.sh                                                 # add --docker
```

Or run each part on its own:

| What | Command |
|---|---|
| Core (shared, harness, gateway, reporting, evals, player) | `python -m pytest` |
| Midnight Mansion | `cd services/mystery; python -m pytest` |
| Fridge Wars | `cd services/kitchen; .venv/Scripts/python -m pytest` (Linux: `.venv/bin/python`) |
| Quiz Showdown | `cd services/quiz; .venv/Scripts/python -m pytest` |
| Live tests (start the 3 real services) | `$env:ARCADE_INTEGRATION=1; python -m pytest gateway/tests/test_integration.py reporting/tests evals/tests` |
| Eval gate (practice model) | `python evals/run.py --model fake` (exit 0 only when every game passes) |
| Site | `cd frontend; npm test; npx nuxt typecheck; npx nuxt build` |
| Docker build from outside | `python scripts/docker_smoke.py` (stack running) |
| `arcade.json` endpoints | `python scripts/check_arcade_json.py --docker` (Docker) or `--native` (dev.ps1) |
| Audits | `npm audit` in `frontend/`; `pip-audit` per environment |
| Logs and alerts | `python scripts/monitor.py` |
| Player launcher | `python player/launcher.py --self-test --dev` |

**Paid runs.** These need a real `LLM_PROVIDER` (a vendor, or `real`), a key and prices in `.env`. Each one shows the expected number of
calls and asks before it starts:

| Run | Command |
|---|---|
| Cost and latency report (20 runs per game) | `python report.py --runs 20` |
| Real-model evals with the model judge | `python evals/run.py --model real --judge` |

## 7. How to stop services

| Build | Stop, data kept | Delete all data too |
|---|---|---|
| Docker | `scripts\stop.ps1` or `./scripts/stop.sh` (`docker compose down`) | `scripts\stop.ps1 -Wipe` or `./scripts/stop.sh --wipe` (`docker compose down --volumes`) |
| Native | `scripts\dev-stop.ps1` (stops the arcade servers on 3100/8300-8303 and closes the `arcade:` windows), or close the windows | Delete `runtime\dev\` |
| Player | Close the AI Arcade window or press Ctrl+C | Delete the data folder (see README) |

## 8. How to add a new game

Use Fridge Wars (the smallest service) as the template. A game is done when the checklist at the end passes.

1. **Service** in `services/<game>/`:
   - `main.py`: a FastAPI app. Every route depends on `shared.arcade.from_gateway`, which checks the internal secret
     and reads the player ID.
   - `rules.py`: every decision lives in code (limits, scoring, validation), never in a prompt.
   - `llm.py`: the model adapter. It reads `shared.arcade.llm_settings()` and must work with `LLM_PROVIDER=fake`. Add
     the game's fixed answers to `shared/fake_model.py`.
   - `requirements.txt`: exact pins.
   - `tests/`.
2. **Every model call goes through `shared.logs.timed_model_call`.** That is where logging, the call recorder, the
   harness budget and the trace happen. Wrap player text with `harness.guard.wrap_untrusted`, clean it with
   `clean_text`, and set a per-game `Budget`.
3. **Finished games report a result:** `{"result": {"game_ref": "<game>:<32-hex id>", "outcome", "points", "effort"}}`
   in the service's reply. Never accept a score from the request.
4. **Gateway:**
   - `gateway/config.py`: add the game to `GAMES`, `OUTCOMES`, `MAX_POINTS` and `_DEFAULT_URLS` (`<GAME>_URL`).
   - `gateway/proxy.py`: add its `ROUTES` (method, path, `uses_model`, `starts_game`).
   - `gateway/results.py`: add its ranking rule.
   - `gateway/tests`: add tests.
5. **Site:**
   - Add the paths to `ALLOWED` in `frontend/server/utils/gateway.ts`. It must mirror the gateway's allow-list.
   - Add `app/composables/use<Game>.ts`, a page under `app/pages/games/<game>/`, and a cabinet in the lobby scene.
6. **Docker:** add a service to `docker-compose.yml` on the `app` network only, using the same hardening block as the
   others (non-root, read-only, `cap_drop: ALL`, healthcheck). Set `<GAME>_URL` on the gateway.
7. **Harness and evals:**
   - Write the game's column of the section 6 table in `HARNESS.md`.
   - Add `evals/cases/<game>.json` (at least 20 cases: `normal`, `edge`, `attack`) and its graders in
     `evals/graders.py`.
8. **Report:** add a fixed scenario to `reporting/scenarios.py`.
9. **Player build:** start the service in `player/launcher.py` (`Arcade.start`) and add its requirements to
   `player/build.py`.
10. **`arcade.json`:** add its `new`, `get`, `action`, `action_body`, `id_field` and `leaderboard`, then run
    `scripts/check_arcade_json.py`.

Checklist: all tests pass, `evals/run.py --model fake` passes, `docker_smoke.py` passes, and a signed-out call to the
new game returns 401.

## 9. Collaboration guidelines

- **Joining:** fork the repository and open a pull request, or ask to be added as a collaborator.
- **Branches:** work on a branch (`feature/<short-name>`, `fix/<short-name>`). Never push straight to `main`. `main`
  changes only through reviewed pull requests.
- **Before every pull request:**
  1. `scripts/test.ps1` (or `./scripts/test.sh`) passes: tests, live tests and the eval gate on the practice model.
  2. `npm test`, `npx nuxt typecheck` and `npx nuxt build` pass in `frontend/` if you touched the site.
  3. If you changed prompts, model settings or game rules: run the evals and say what changed in the pass rates. If
     you have approval for paid calls, run them on the real model too.
  4. Explain in the pull request what changed and how you tested it. CI (`.github/workflows/ci.yml`) runs the same
     checks.
- **Never commit:**
  - `.env`, API keys, JWT or internal secrets, or passwords
  - databases, logs, traces or `runtime/`
  - real player data
  - practice reports in place of real ones

  Run `git status` before every commit.
- **Security rules:**
  - Scores and verdicts are decided only in code.
  - No route accepts a score.
  - No secret goes into a prompt the player can influence.
  - New routes go into both allow-lists.
  - Error messages never echo input.
  - Security testing only against your own local stack with made-up accounts.
- **Paid calls:** never run `--model real`, `report.py` with a real model, or `-RealModel` without the project
  owner's approval. The spending limits are a safety net, not permission.
- **Style:** small functions, type hints, exact dependency pins. Add a test for every bug you fix.
