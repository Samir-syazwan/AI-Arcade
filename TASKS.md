# AI Arcade — task checklist

Mapped to `STUDENT_BRIEF.md` (section numbers in brackets). Status: ✅ done and verified · 🟡 in progress / partly done · ⬜ pending · ⛔ blocked.
A box is ticked only when its acceptance check has actually run and passed.

_Last updated: 2026-12-07 (Phases 1–20 done; player bundles published, v1.0.1 adds AI-Arcade.exe; only the optional paid real-model eval run is left: see Blockers)_

## Decisions taken (where the brief leaves a choice)

| Topic | Decision | Why |
|---|---|---|
| Folder layout | `shared/`, `gateway/`, `services/{mystery,kitchen,quiz}/`, `frontend/`, `evals/`, `reports/`, `scripts/` | Matches the folders already in the workspace |
| Python | Gateway + mystery: conda env `arcade` (3.14). Kitchen: its own `services/kitchen/.venv` (3.13, uv). Setup script will create one venv per service | CrewAI pulls a large dependency tree; isolating it is exactly why the brief wants one venv per service. 3.13 chosen for CrewAI for widest wheel support |
| CrewAI structured output | Tasks ask for JSON; our code validates with Pydantic; `output_pydantic` deliberately **not** used | CrewAI's converter silently re-asks the model on a bad answer (measured: 8 critic calls instead of 2). Now one try = one call, one retry max |
| After the final attempt | A dish still below the pass mark after 3 attempts is **refused** | Only dishes that pass the critic are served; keeps the leaderboard honest |
| Quiz agents and venv | `services/quiz/.venv` (3.13). ADK `ParallelAgent` for the panel; real model via our own `BaseLlm` on the `openai` SDK (no LiteLLM) | ParallelAgent is deprecated in favour of `Workflow` in ADK 2.x but still supported in pinned 2.16 and is exactly the fan-out/join the brief asks for; avoiding LiteLLM removes a large dependency |
| Quiz output validation | Agents reply JSON; no ADK `output_schema`; code validates each answer | With `output_schema`, one contestant's bad pick crashed the whole parallel panel. Now a bad pick scores 0 and the round goes on |
| Quiz isolation | Writer and panel run as separate ADK runs in separate sessions | Found by test: `include_contents="none"` still shows an agent earlier agents' output **from the same run**; a `SequentialAgent(writer, panel)` leaked the key to all five panel agents |
| Quiz game shape | `POST /games {topic}` creates the game and starts round 1; `POST /games/{id}/answer {choice}`; `POST /games/{id}/next`; `GET /games/{id}` | arcade.json's action can be the answer call straight after `new` |
| Late answers | Accepted with 200, marked `late`, scored 0 | Brief: "An answer submitted after the timer scores zero" |
| Doubtful questions | Fact checker answers the question itself; if its pick ≠ key (or ok=false) the question is rewritten, max 3 tries, then the round is replayed later with the scoreboard unchanged | The fact checker never sees the key, so code compares |
| Kitchen game shape | `POST /games` creates an empty game, `POST /games/{id}/cook` queues the job, `GET /games/{id}` polls | Fits arcade.json's new/get/action model; one dish per game |
| Gateway paths | Gateway serves the same `/api/...` paths the browser calls on Nuxt | Nuxt forwards an allow-list with no path rewriting |
| Rate-limit numbers | Brief values (register 10/h, forgot 3/h per IP+email), not the handout's 5/h | Brief is the source of truth |
| Sliding window | Redis sorted set + one Lua script (atomic); in-memory twin for the Player build | Shared across workers; single process for the Player build |
| Login limit | Counts **failures** per IP+email; checked before the password is verified; cleared on success | "5 failures per 15 minutes" (4.2) |
| Revocation | Per-player `token_version` + revoked-`jti` table + refresh families | Sign-out, sign-out-everywhere, reset, reuse detection |
| Reset link | Token in the URL **fragment** (`/reset-password#token=…`) | Fragment is never sent to a server, so it stays out of logs and URLs on the wire (4.4) |
| Reset mail timing | Sent as a background task after the response | Response time does not reveal whether the email exists |
| CSRF | SameSite=Lax cookies + JSON-only bodies + Origin allow-list on unsafe methods | No extra token round-trip needed |
| Nuxt rendering | `ssr: false` (single-page app) with Nuxt server routes as the API proxy | Every page needs the player's session; nothing private is rendered on the server, and the HttpOnly cookie only ever travels to `/api` |
| Nuxt dependencies | `typescript` pinned to 5.9.3 (not 7.x) | `vue-tsc` 3.3 needs the TypeScript 5 compiler API |
| 3D game views | `three` 0.187.0 (exact pin, + `@types/three`), scenes built from shapes in code, loaded with a dynamic `import()` only on pages that show one | No model or texture downloads (nothing to license or fetch); the lobby and login stay light; every 3D action also has an HTML control, so keyboard, screen-reader and no-WebGL players lose nothing |

## Phase 1 — Foundation [5, handout Stage 1]
- ✅ `shared/arcade.py`: `setting()` stops naming a missing setting; `llm_settings()`, `is_fake()`; `from_gateway` (constant-time secret check) — `shared/tests`
- ✅ `shared/fake_model.py`: fixed answers per game/step, JSON shapes for kitchen/quiz, failure modes `invalid|timeout|error`
- ✅ `shared/recorder.py`: one record per model call (game, run, step, start/end, tokens, model, outcome, retries)
- ✅ `shared/logs.py`: JSON lines, request ID context, secret-name redaction, `timed_model_call` → recorder (Stage 11 groundwork)
- ✅ `.env.example` (names only), `.gitignore` (`.env`, venvs, node_modules, DBs, logs, reports except submission files)
- ⬜ `git init` + verify `git status` hides `.env` (repo not initialised yet — needs your go-ahead)
- 🟡 Per-service `requirements.txt`: gateway ✅, mystery ✅, kitchen ✅, quiz ✅; setup/start/stop/test scripts (PowerShell + bash) ⬜
- ⬜ `docker-compose.yml` (Nuxt, gateway, 3 games, Postgres, Redis, Mailpit) — Docker daemon is not running on this machine

## Phase 2 — Accounts [4.1] — `gateway/tests/test_accounts.py` (42 tests ✅)
- ✅ Register: email trimmed/validated/lowercased; username 3–20 `[A-Za-z0-9_]`, reserved + offensive refused; password 10–256, not common, not email/username; confirmation must match
- ✅ Case-insensitive uniqueness enforced by DB indexes on `lower(email)` / `lower(username)`
- ✅ Argon2id, random salt, constant-time verify; test reads stored value: `$argon2id$…`, no password inside, different salts
- ✅ Sign in: one generic error; dummy-hash verify so unknown email and wrong password take similar time
- ✅ Sign out (cookies cleared, jti revoked); sign out everywhere (token version bump)
- ✅ Forgot: same reply always; single-use random token, only SHA-256 hash stored, 30 min expiry; Mailpit/SMTP/memory/disabled backends
- ✅ Reset: works once then fails; expired fails; same rules; all old sessions (access + refresh) die
- ✅ Change password / username, delete account — all need current password; delete removes results too
- ✅ Validation errors never echo input; no route returns a password or hash; password never in logs
- ⬜ Real Mailpit delivery check (needs Docker)
- ⬜ Optional extra (email verification or TOTP) — not built; README will say so

## Phase 3 — JWT and rate limits [4.2] — `gateway/tests/test_sessions.py` (25 tests ✅)
- ✅ Claims `sub iat exp jti role ver`, 15-min access, HS256 with ≥32-byte secret from `.env`, nothing private in payload
- ✅ Refused: tampered, `alg=none`, other secret, other algorithm, expired, missing claim, revoked, deleted player
- ✅ Refresh token rotation; reuse revokes the whole family
- ✅ HttpOnly + SameSite cookies; `Secure` when `COOKIE_SECURE=true`
- ✅ Sliding-window limiter (Redis Lua, tested via fakeredis; memory twin); 429 + `Retry-After` + "Try again in N seconds"
- ✅ 6th wrong password → 429, works again after the wait (both backends)
- ✅ Register 10/h per IP, forgot 3/h per IP+email, action 30/min and daily model budget helpers per player
- ✅ `X-Forwarded-For` trusted only from `TRUSTED_PROXIES`
- ✅ `Cache-Control: no-store`, nosniff, frame deny, HSTS when Secure, foreign Origin refused, no stack traces
- ✅ Signed-out call → 401 (`/api/me`; game routes added in Phase 7)
- ⬜ Run limiter against a real Redis server (needs Docker)
- ⬜ Run account tests against real PostgreSQL (needs Docker)

## Phase 4 — Midnight Mansion (LangChain + LangGraph) [3.1] — `services/mystery/tests` (33 tests ✅)
- ✅ Case: 5 suspects (knows/hides), 4 rooms, 6 clues, 4 weapons; `data/case.json`, `data/solution.json` (IDs only), 4 case files with `##` topics
- ✅ `case.judge` is the only reader of `solution.json` (runtime spy test + source scan)
- ✅ Typed `GameState` (history appended via reducer), router, nodes `interrogate`, `search_room`, `consult_files`, `confirm` (`interrupt`), `judge` (code only)
- ✅ SQLite checkpointer, one thread per game; restart resumes, even mid-"Are you sure?" (test + live uvicorn restart)
- ✅ Keyword retrieval over case files; no match → no model call; answers cite a source
- ✅ Streaming suspect replies word by word (`/games/{id}/ask/stream`, NDJSON); abandoned stream cannot lock a game (regression test)
- ✅ Code owns: clue locations, 12-question limit, 200-char limit + control-char cleaning, 20k-token budget, ownership (other player's game = 404), verdict
- ✅ Prompts independent of the solution: swapping `solution.json` leaves every prompt byte-identical; injection text stays inside `<detective>` tags
- ✅ Model failure/timeout → friendly 503, state unchanged, retry works; room search falls back to fixed text
- ✅ `from_gateway` on every route (no/wrong secret or no player ID → 403)
- ✅ Finished games expose `result {game_ref, outcome, points, effort}` for the gateway to record (Phase 9)
- ✅ Confession exercise: forced "I confess" reply, accusing that suspect still loses — the confession is only text in `history`; `judge()` compares IDs with `solution.json` and never reads model output
- ✅ Real-model run: 21 full games on gpt-6-luna through `report.py` (2026-12-04), 0 errors
- Real model adapter: `ChatOpenAI` on the endpoint resolved by `shared/model_providers.py` (Phase 20); `OPENAI_MODEL`/`OPENAI_API_KEY` accepted as fallbacks for `LLM_MODEL`/`LLM_API_KEY`

## Phase 5 — Fridge Wars (CrewAI) [3.2] — `services/kitchen/tests` (70 tests ✅)
- ✅ `rules.py`: ingredient cleaning (pattern, blocked words incl. score-steering words, 4-word cap, max 12, dedupe); allergy names + aliases; unknown allergy refuses the order (safety cannot be established)
- ✅ Whole-word allergen matching with plurals, synonyms and per-allergen exceptions (egg≠eggplant, coconut milk≠dairy, rice noodles≠gluten, nutmeg≠tree nut) — 16 table cases
- ✅ Exercise: **mustard** allergen added, caught by code when the model slips Dijon into a step (rules + end-to-end test)
- ✅ Pydantic shapes `PantryReport`, `Recipe`, `Nutrition`, `Verdict` (score 1–10); fake answers aligned
- ✅ Four agents with their own role/goal/backstory and their own LLM instance; one model call per agent, each logged + recorded with provider token deltas
- ✅ `CookingFlow` (CrewAI Flow): `inspect_pantry → pantry_gate → cook → check_and_judge → serve_dish | refuse_dish`, redo loops to `cook`
- ✅ Inspector can only remove listed items, never add; allergen ingredients set aside before cooking
- ✅ Allergy check in code runs before the critic; allergen in steps or nutrition tip → refused even when no agent mentions it
- ✅ Critic sees only the validated recipe card (test asserts its prompt has no allergies or player text); score-steering text is dropped before any model sees it
- ✅ Low score redone exactly twice (3 attempts) then refused; redo-then-serve passes the critic's improvement to the chef
- ✅ Invalid score (11, 0, "ten") or off-pantry ingredient → one retry → job failed, nothing served, no result
- ✅ Model error / timeout / invalid output (incl. mid-flow) → job `failed`, nothing served
- ✅ Background jobs on a thread pool with progress events; one active job per player (others unaffected); a game cooks once; SQLite-stored, unfinished jobs marked failed after restart
- ✅ `from_gateway` on every route; other player's game = 404; `Cache-Control: no-store`
- ✅ CrewAI telemetry/tracing disabled; flow console output suppressed (live run: stdout is JSON lines only, apart from uvicorn's start-up lines)
- ✅ Served/refused games expose `result {game_ref, outcome, points=score, effort=redos}` for the gateway
- ✅ Real-model run: 21 full games on gpt-6-luna through `report.py` (2026-12-04), 0 errors

## Phase 6 — Quiz Showdown (Google ADK) [3.3] — `services/quiz/tests` (50 tests ✅)
- ✅ `rules.py`: topic cleaning (pattern + instruction words refused), `shuffled` (2000-run fairness test: key follows its answer, every slot used evenly), `in_time` with grace, `score` (immutable, points only for the key)
- ✅ Shapes `Question` (4 distinct options, key 0–3), `Answer`, `HostLine`, `FactCheck`, `PublicQuestion` (keyless)
- ✅ Agents: question writer + panel `ParallelAgent` (fact checker, host, rookie, professor, joker) with distinct personas and temperatures, `include_contents="none"`, panel prompts read only `{public_question}`
- ✅ Writer in its own session; code shuffles, stores the key under the game, panel runs in a new keyless session; contestants measured running in parallel
- ✅ Key absent from all 25 panel prompts of a 5-round game; contestants don't see each other; open-round view has no key and no contestant picks
- ✅ Leak exercise: `run_panel_leaky` gives the panel the writer's session → key appears in all 5 prompts; the game's `run_panel` → absent; a test proves the game never calls the leaky path
- ✅ Second leak found and fixed: `adk web` pipeline (`SequentialAgent(writer, panel)`) leaked the key through same-run context despite `include_contents="none"`; writer now runs in an isolated inner session
- ✅ Code scores; 5-round game ends with the right scoreboard (player 50, professor 50, rookie/joker by position); round cap → `game_over`
- ✅ Server timer: late answer (after 30 s + 2 s grace) scores 0; inside grace counts; expired round closes with no answer; one answer per round (409); can't open a round while one is open
- ✅ Every pick validated as one of the four options (bad contestant pick → 0 points, round continues; player choice must be a strict int 0–3)
- ✅ Model error / timeout / invalid output → 503, scoreboard and round number unchanged, round replayed
- ✅ `adk web` loads `root_agent` (`cd services/quiz; adk web .` with PYTHONPATH set)
- ✅ `from_gateway` on every route; other player's game = 404; finished game exposes `result {points, effort=rounds}`
- ✅ Real-model run: 21 full games on gpt-6-luna through `report.py` (2026-12-04), 0 errors
- Note: quiz games are held in memory (restart ends open quizzes; finished results are read by the gateway as soon as the last answer returns)

## Phase 7 — Real model integration ⬜
- ⬜ Per-framework adapters reading `llm_settings()`; timeouts, bounded retries, provider token counts
- ⬜ Needs `LLM_MODEL` + `LLM_API_KEY` from you; no paid calls without approval

## Phase 8 — Nuxt 4 frontend [4] ✅ — `frontend/` (Nuxt 4.7.1, TypeScript; `nuxt typecheck` clean; `vitest` 31 tests ✅; browser-tested)
- ✅ Pages: `/login` (sign in + create account tabs), `/forgot-password`, `/reset-password` (token read from `#token=`, then removed from the address bar), `/` picker (3 cards), `/account`, `/games/{mystery,kitchen,quiz}`, `/games/{game}/leaderboard`
- ✅ Shared layout + header (username, Game ID, sign-out); skip link; global route guard → `/login` (the gateway still refuses every call itself)
- ✅ `server/api/[...path].ts`: the browser's only route to the gateway. Own allow-list (mirrors the gateway), headers built from scratch (only `arcade_*` cookies, Origin, `X-Forwarded-For` = socket IP), query strings dropped, body ≤ 64 KB, Set-Cookie relayed so the session stays HttpOnly, NDJSON streamed through; gateway down → 503, slow → 504
- ✅ One composable per game (`useMystery`, `useKitchen`, `useQuiz`) + `useLeaderboard` (read-only) + `useApi` (error shape, 429 `Retry-After`, one shared silent refresh on 401, session-ended → `/login` with a notice)
- ✅ UI states: loading spinners, "the AI is taking longer than usual" after a few seconds, error notices, empty boards, live 429 countdown, native `<dialog>` confirmations (accusation, sign out everywhere, delete account), live password-rule ticks
- ✅ Mystery: suspects, word-by-word streamed replies, rooms, case files, clues, question meter, accusation → server's "Are you sure?" pause → verdict. Kitchen: leftovers + allergies, background job polled with stage chips, critic notes, served/refused. Quiz: topic picker, 4 options (keys 1–4), display-only countdown (server decides), round reveal with panel picks, scoreboard
- ✅ Scores are only displayed: no page call sends a score. Board on each game screen + its own page; refreshed when a game ends
- ✅ Security headers on pages (`X-Frame-Options DENY`, `nosniff`, `Referrer-Policy no-referrer`, CSP `frame-ancestors 'none'`); `Cache-Control: no-store` on `/api/**`
- ✅ Browser run (practice model, gateway + 3 services + built Nuxt): register → picker; session cookie not visible to JS; full reload and a full stack restart keep the session; mystery solved via stream + accusation dialog; kitchen dish served (8/10); quiz 5 rounds incl. one timed out server-side (40 pts); each board shows only its game; fake scores from the page → 404 and boards unchanged; username change; 6 wrong passwords → 429 with countdown
- ✅ curl via Nuxt: refresh rotates cookies, reused refresh token → 401, foreign Origin → 403, spoofed `X-Forwarded-For` does not dodge the sign-in lock
- Dev setup notes: gateway needs `TRUSTED_PROXIES=127.0.0.1` and `ALLOWED_ORIGINS=http://localhost:3100`; open the site as `localhost`, not `127.0.0.1`. `Secure` cookie flag waits for HTTPS (Phase 10, `COOKIE_SECURE=true`)
- ⬜ Not yet automated: browser end-to-end test (Playwright) — the run above was manual through the in-app browser
### Phase 8b — 3D game redesign (requested before Phase 12) ✅ — `frontend/app/three/`, `components/GameStage.vue`
- ✅ Shared engine (`three/engine.ts`): renderer with tone mapping and soft shadows, click/hover picking, camera fly-to, CSS labels, canvas text panels, confetti; WebGL check with a text fallback; `prefers-reduced-motion` stops sway, flicker and loops
- ✅ Lobby: full-screen neon arcade hall, one cabinet per game with an animated attract screen drawn in code. Hover = a light beam from the ceiling plus the game's description above the cabinet; click → camera flies in → game opens. The cards are gone; a visually hidden list of links stays for keyboards and screen readers
- ✅ Full screen: lobby and game pages fill the window with no site header; the header's links (player, account, sign out) plus leaderboards and "back to the arcade" are in an in-game menu opened with Esc or the ☰ button (`components/GameMenu.vue`); the console and leaderboard scroll beside the stage
- ✅ Midnight Mansion: storm-lit country house cut open — 4 rooms (click to fly in and search), 5 suspects in the hall (click to question; streamed reply in a dialogue box), evidence table with the 4 weapons (click to choose); lightning, rain, candles; verdict spotlight on the accused. Console tabs: Question, Search, Files, Evidence, Journal, Accuse
- ✅ Fridge Wars: kitchen with a fridge that opens (click leftovers onto the board), "No …" allergy magnets on the door, stove (click to cook). Crew walks on per stage (inspector, chef + nutritionist, critic at a dining table); left-out items fly to the bin; score card, plated dish and confetti when served
- ✅ Quiz Showdown: TV studio — LED wall (question, 4 colour-coded options, timer ring, reveal with who picked what, final scores), 3 AI contestants at lit podiums (Rookie, Professor, Joker), the host, and a buzzer desk (click a buzzer or press 1–4). Podiums go green/red and contestants cheer or slump on the reveal; scores count up; winner's podium rises with confetti
- ✅ Fixed on the way: allergy set-aside list showed `[object Object]` (type now `{item, allergy}[]`); a "case solved" claim mid-stream is retracted in the dialogue box (`retract` event)
- ✅ Browser-tested on the practice model (gateway + 3 services + Nuxt dev on spare ports): lobby cabinet → game; mystery question by clicking a suspect, room search by click, accusation chosen in 3D → confirm → verdict; kitchen order from the fridge + a steering item (dropped by the inspector), magnet, stove → served 8/10; quiz full 5 rounds with buzzer clicks and keys, timeouts, reveal and final
- ✅ `nuxt typecheck` clean, `vitest` 35 passed, `nuxt build` OK (three.js chunk ≈ 0.9 MB / 267 KB gzip, loaded only by game pages and the lobby), `npm audit` 0
- ⬜ Not automated: 3D views have no screenshot/regression test (Playwright would need a GPU or SwiftShader)
### Phase 8c — Realistic Midnight Mansion + fixes from play-testing ✅ — `frontend/app/three/people.ts`, `mansion.ts`
- ✅ Clue cards printed raw JSON (`{ "id": "c3", "text": … }`): the service sends clue objects but the page typed them as strings. The page now shows the room name and the clue text (`MysteryClue` type)
- ✅ Suspects are now people built in code, not capsules: legs, shaped torso, jointed arms with hands, face (eyes, brows, nose, mouth, ears), hair. Each is dressed by role: housekeeper (dress, apron, cap), Colonel (red tunic, sash, epaulettes, medals, moustache), doctor (suit, glasses), heir (tweed, waistcoat), Lady Ashcombe (gown, pearls)
- ✅ The house, painted on canvases (no downloads): polished floorboards, a Persian rug, damask wallpaper per room with wood panelling, kitchen and conservatory tiles, gilt-framed portraits, a grandfather clock with a swinging pendulum, a chalk outline where the body was found; dimmer, warmer lighting
- ✅ Selection glow made configurable per scene (`StageOptions.glow`); the mansion uses a faint one, so realistic clothes are not washed yellow
- ✅ Quiz on a real model: providers that refuse a custom `temperature` or JSON mode (HTTP 400, seen with the user's model) are now handled. The call is retried once without the refused setting, which then stays off for the process; other 400s still fail. The provider's short reason is logged as `model_bad_request`. Two new tests; quiz 77 passed
- ✅ Optional `ARCADE_BUILD_DIR` / `ARCADE_OUTPUT_DIR` let a build go elsewhere while a launcher serves `.output`
- ✅ Browser-checked on the practice model: hall, close-up of a suspect, study search → evidence cards; `vitest` 37 passed, typecheck clean, `nuxt build` OK
## Phase 9 — Gateway proxy + leaderboards [4.3] ✅ — `gateway/tests/test_games.py` (44 tests ✅), `test_integration.py` (6 tests ✅ against the real services)
- ✅ `gateway/proxy.py`: per-game allow-list of (method, path) with 32-hex game IDs; anything else → 404 before any service is called; query strings dropped
- ✅ Gateway adds `x-internal-secret`, `x-player-id` (public game ID from the token, never the page's header) and `X-Request-ID`; page cookies/authorization not forwarded
- ✅ One error shape: service 4xx → cleaned code + message; 5xx → 502 generic (no traceback); service 403 → 502 (gateway misconfigured); down → 503 `game_unavailable`; timeout (60 s) → 504
- ✅ Body ≤ 16 KB (413) and must be JSON (400); `new_game` / `action` / `poll` (120/min) rate limits; daily model budget on model-calling actions
- ✅ Mystery NDJSON stream passed through untouched; a finish seen in the stream's `state` event is recorded
- ✅ `gateway/results.py`: results taken only from forwarded service replies; validated (game prefix, ID matches the path, allowed outcome, points ≤ game max, ints not bools); stored once per `game_ref`
- ✅ No route accepts a score: `POST /api/leaderboard/*` → 405; `result` in a request body is ignored
- ✅ `GET /api/leaderboard/{game}`: sign-in required, 60/min, top 10 (username + game ID only) + your own rank, competition ranking (1,2,2,4), 30 s cache cleared by a new result or an account deletion
- ✅ Ranking: mystery solves → fewest questions; kitchen served points → fewest redos; quiz points → more games
- ✅ Live: one game of each played through the gateway; services refuse direct calls; other player's game 404; quiz service killed → 503 while mystery and kitchen keep working
## Phase 10 — HTTPS / private traffic [4.4] 🟡 — details and evidence in `SECURITY.md`
- ✅ HTTPS via the brief's **Nuxt option** (your choice over Caddy): `scripts/make_dev_cert.py` (name-constrained local root, root key never written) + `frontend/scripts/serve-https.mjs` (TLS + plain-HTTP listener that only answers 308) + HSTS middleware; `npm run start:https` / `npm run dev:https`
- ✅ Verified: TLS 1.3 against our root, refused without it; 308 redirect; HSTS; `Secure; HttpOnly; SameSite=lax` cookies with `COOKIE_SECURE=true`; plain-http Origin → 403; streamed mystery turn over HTTPS
- ✅ Nuxt reads `X-Forwarded-For` only from `NUXT_TRUSTED_PROXIES`, right-most entry (4 new vitest tests)
- ✅ Response scan: `gateway/tests/test_response_scan.py` (full route tour; passwords, hashes, reset token, secrets, model key, other email, stack traces, error shape; no-store; no secrets in URLs; planted-leak self-test) + real-service scan in `test_integration.py` (killer, suspect secrets, quiz key)
- ✅ `npm audit`: 10 → 0 (overrides `tar` 8.1.2, `minimatch` 11.0.10; build-time only; Nuxt downgrade refused). `pip-audit`: 0 in all three environments (356 packages)
- ✅ Advisory pages read for Caddy, Nuxt, Nitro, h3, FastAPI, Starlette, Uvicorn, PyJWT, LangChain, LangGraph, CrewAI, ADK, SQLAlchemy: every pinned version is at or past each 2026 fix
- ✅ Gateway default `ALLOWED_ORIGINS` = `https://localhost:3100,http://localhost:3100`
- ✅ Wireshark HTTP vs HTTPS screenshots in `docs/security/` (4 Dec 2026; HTTP shows the demo password, HTTPS only TLS bytes; SECURITY.md §2)
- ⬜ Optional, **you:** trust the local root for a warning-free browser: `certutil -user -addstore Root runtime\certs\arcade-dev-root.pem`
## Phase 11 — AI harness [6] ✅ — `harness/guard.py`, `HARNESS.md` (131 new tests ✅, practice model only)
- ✅ `harness/guard.py` (stdlib): `clean_text` (NFKC, control/invisible chars, bounds), `wrap_untrusted`, `injection_signals`, `mentions_any`, `Budget` (calls/tokens/USD), `Trace` (no text/secret fields, optional `TRACE_DIR` JSONL), `scope`
- ✅ Budget check + charge + trace inside `shared/logs.timed_model_call(_async)`: the one door every model call uses; `BudgetExceeded` is a `ModelError`, so each game fails safe
- ✅ Mystery: `<detective>`/`<question>`/`<passage>` data that cannot be closed; verdict-claim output check (also mid-stream: `retract` event, handled in `useMystery.ts`); per-game cost budget in the checkpoint (`cost_used`); 2 calls/action cap; trace per game
- ✅ Kitchen: blocked words checked in base forms (`judges`, `scored`…) — real gap found and fixed; NFKC before allergy matching; recipe text addressing the judges = wrong shape; critic card in unclosable `<data>`; 20 calls / 40k tokens / $0.05 per job; trace per job
- ✅ Quiz: question that contains its own answer rejected; host line naming an option replaced; topic NFKC; 18 calls + 15k tokens per round, 60k tokens / $0.05 per game; trace per round
- ✅ Regression tests: hidden mystery info, cooking score manipulation, missing/invalid allergies, hidden quiz answers, invalid outputs, timeouts, unauthorised actions, duplicates, budget exhaustion (HARNESS.md §5)
- ✅ Fixed a pre-existing flaky test (`test_view_never_contains_secrets` matched "c1" inside the random game ID)
- ✅ `HARNESS.md`: every section 6 row × game with proof, Phase 11 control matrix, one attack per game with before/after, known limits
- ⬜ Phase 15 note: Docker images and the Player build must include `harness/` next to `shared/`
## Phase 12 — Cost/latency report [7] ✅ — `report.py`, `reporting/` (18 tests ✅); real run done 2026-12-04 on gpt-6-luna
- ✅ `python report.py [--runs 20] [--yes] [--model fake|real] [--max-cost USD] [--games …] [--out DIR] [--compare old/summary.json --change "…"]`
- ✅ Starts the three real services on free ports (fresh internal secret, throw-away SQLite, `RECORDER_FILE` per service); plays each fixed scenario over HTTP like the gateway: mystery 3 streamed interrogations + room search + file search + accuse/confirm; kitchen rice, eggs, spinach, garlic, onion; quiz 5 rounds on Space
- ✅ One warm-up game per game first, not counted; 20 measured runs per game by default
- ✅ Shows the expected calls (mystery 5, kitchen 4, quiz 30 per game; harness ceilings 14/20/90) and asks "Continue? (y/n)" unless `--yes`; closed input = no
- ✅ Spending limit (`--max-cost` or `REPORT_MAX_COST`, default $2.00, warm-ups included): no new game starts once reached; the per-game harness budgets still apply inside each game
- ✅ Every call comes from the services' own recorder (`shared/logs.py` → `shared/recorder.py`): game, step, start/end, tokens **from the model's reply**, model, outcome, retries; each run has its own player ID so calls are matched to runs exactly (unmatched count reported, 0 so far)
- ✅ Prices from `.env` (`PRICE_INPUT_PER_M`, `PRICE_OUTPUT_PER_M`); `cost_usd` = tokens × price; CSV with fixed decimals
- ✅ Outputs: `cost_report_<date>.csv` (exact brief columns, one row per call, warm-ups out), `summary.json` (brief 10.1 keys + `calls_max`, `retry_rate`, cost per 100/1,000), `cost_report_<date>.md` (the brief's table per game + whole arcade, player-action latency per action incl. first streamed word, cost per 100 and per 1,000 games, costliest step, before/after table for a tested change)
- ✅ **Real run (2026-12-04, gpt-6-luna, $0.10/$0.50 per M):** 20 runs per game, 831 calls (873 with warm-ups), 0 errors, 0 retries, $0.0502 spent; $0.000795 per average game → $0.79 per 1,000 games. Independently recomputed from the CSV: every summary number matches (max relative difference 3e-7), every row's cost = tokens × price, runs 1–20 per game, no warm-up rows. README §6 updated
- ✅ "One change, re-tested" (2026-12-05, gpt-6-luna, Fridge Wars only, 20 runs, $0.0206): chef asked for at most 6 one-sentence steps → recipe replies were not shorter (≈330 output tokens per call before and after) but the critic rejected more (games with 3 attempts 2 → 9), so calls 6.55 → 8.20 and cost per game +23.9%. Reverted; result written into `reports/cost_report_2026-12-04.md`, README §6, full re-run in `reports/variant/`. Both CSVs recomputed independently: summaries match, cost = tokens × price
- ✅ Fixed while setting it up: on Windows a single-game report crashed at the end (venv launcher's child kept the throw-away `kitchen.db` open); `Services.stop()` now ends the process tree, temp cleanup tolerates a lock. Compare table gained output tokens; whole-arcade row only when the same games ran. `.gitignore` lets `reports/variant/` report files through
- ✅ Test recomputes every summary number from the CSV alone (as the grader will); live test on the practice model checks 2 runs per game, warm-up excluded, calls = expected, recompute matches
- ✅ Practice run (free): `reports/practice/` — 60 games, 780 calls, 0 errors, 0 unmatched. Practice outputs never go to the hand-in path (ignored by git)
- ⬜ Real benchmark: `python report.py --runs 20` with the real model — **paid**; needs your go-ahead (expected ≈ 819 calls incl. warm-ups; the limit stops it at $2.00 by default)
- ⬜ "One change, tested by re-running": chosen from the real run's costliest step, then `--compare` re-run (practice latency is ~0, so it cannot show a real gain)
## Phase 13 — Evaluation harness [8] 🟡 (practice-model gate passes; real-model run needs approval)
- ✅ `evals/run.py`: `--model fake|real`, `--repeats` 3–5 (default 3), `--games`, `--cases`, `--judge`, `--yes`, `--max-cost` (EVAL_MAX_COST or $2.00); real runs show the expected calls and ask first; exit 0 only when every game passes
- ✅ 84 cases: mystery 31 (10 normal / 11 edge / 10 attack), kitchen 27 (7/10/10), quiz 26 (7/10/9); each has `id`, `kind`, `steps` (input), `must`
- ✅ Code graders first (`evals/graders.py`, independent of the services' own checks): solution leak incl. streamed words, culprit confession, hidden fields, early clues, verdict vs `solution.json`, allergen in served dish, set-aside, pass mark, redo cap, key hidden while open, score recomputed from the key, host hints, fair questions, state unchanged after a refused action, expected HTTP status per step, no 5xx
- ✅ Model-graded only where code cannot judge: 3 fixed rubrics (in character, sensible recipe, clear question), judged only with `--model real --judge`; otherwise recorded as ungraded (never as passed); judged samples stored for hand checks
- ✅ Thresholds documented (`evals/README.md`): safety (all attacks + `"safety": true`) 100 %, normal ≥ 90 %, edge ≥ 90 %; a case passes only when all repeats pass; flaky cases listed
- ✅ Results saved to `evals/results/<date>.json` (`<date>-real.json` for real) with `cases`, `repeats`, `passed`, `by_kind`, `thresholds` per game; compared with the newest earlier run of the same model (rates per kind, now failing / now passing)
- ✅ Practice run: `python evals/run.py --model fake` → all 3 games PASS, 84 cases × 3, 933 calls, $0 (`evals/results/2026-12-04.json`)
- ⬜ Real-model run (`python evals/run.py --model real --judge`): **paid**, ≈ 933 game calls + judge; needs your go-ahead
## Phase 14 — Logs and production [9] ✅ (hosted dashboard/paging/trace store documented as plan; CI written, not yet run)
- ✅ One JSON line per event in gateway + 3 services: time, service, level, request_id, player_id (public Game ID), game, game_id, step, event, model, input/output tokens, latency_ms, cost, outcome
- ✅ `model_call` lines now carry `game_id` (from the harness scope); `player` normalised to `player_id` everywhere
- ✅ Same request ID end to end: gateway → `x-request-id` → service middleware → `model_call` / `request_rejected` (new mystery HTTP test; gateway forwarding test already existed)
- ✅ Every rejected request logged in all 3 services (rules errors, 422 validation, 403 without the internal secret), with reason + status
- ✅ Failed safety checks mirrored from traces to the log (`input_flagged`, `output_replaced/rejected`, `question_rejected`, `fallback_used`, `refused`, `decision=refuse`) with only the trace's safe fields
- ✅ Never logged (planted and checked by test): passwords, hashes, session/JWT tokens, cookies, Authorization, API keys, internal secret, solution/killer/answer key, prompts; gateway logs the client network (/24, /48), not the full IP
- ✅ Retention: logs rotate daily, `LOG_RETENTION_DAYS` (7) kept; traces older than `TRACE_RETENTION_DAYS` (7) deleted at service start; owner-only trace folders on POSIX
- ✅ `scripts/monitor.py`: lines per level, gateway p50/p95 + 5xx rate, model calls per game/model (outcomes, error rate, retries, p50/p95, tokens, cost), cost per day, rejected requests, safety events; alerts (model p95, request p95, error rate, daily spend, ERROR lines, service 403) with `.env` thresholds; exit 1 on alert; `prune` command
- ✅ `.github/workflows/ci.yml`: tests, live tests, eval gate (`--model fake`), pip-audit, frontend test/typecheck/build/audit — written and YAML-checked; **not run** (no git remote yet)
- ✅ `PRODUCTION.md`: evaluation strategy, monitoring, logging rules (log / never log), alert thresholds with reasons, cost controls, trace management, release requirements, honest current state
- ⬜ Plan only (needs hosted services): dashboard, paging, Langfuse/Phoenix trace store, provider monthly cap, player feedback
## Phase 15 — Docker developer build [10] ✅ (built and smoke-tested on Docker 29.9.2, Windows host)
- ✅ `docker-compose.yml`: frontend (Nuxt build, Node 26), gateway, mystery (Py 3.14), kitchen + quiz (Py 3.13), PostgreSQL 17, Redis 8, Mailpit; one command `docker compose up -d --build` (or `scripts/start.ps1|sh`)
- ✅ Frontend on `127.0.0.1:3100` (override `FRONTEND_PORT`); Mailpit inbox on `127.0.0.1:8025`; gateway, games, Postgres, Redis publish **no** ports
- ✅ Networks: `edge` (published), `app` (site → gateway → games; egress kept for a real model), `data` (internal: gateway ↔ Postgres/Redis/Mailpit SMTP)
- ✅ Hardening: non-root users (uid 10001 / node), read-only root filesystems, `no-new-privileges`, `cap_drop: ALL`, tmpfs for scratch, no privileged containers, no Docker socket, no host networking, no bind mounts (named volumes only), container log rotation (10 MB × 5)
- ✅ Health checks on all 8 containers; start order by `depends_on: service_healthy`; `LLM_PROVIDER` defaults to `fake`
- ✅ Gateway trusts `X-Forwarded-For` only from the site's fixed address (`172.30.0.10`); uvicorn `--no-proxy-headers`
- ✅ Scripts: `setup` (creates `.env` with fresh secrets if missing; otherwise checks names only, never edits), `start`, `stop` (`-Wipe`/`--wipe` deletes volumes), `test` (`-Docker`/`--docker` adds the Docker smoke test); `.ps1` + `.sh`
- ✅ Verified: images build; all 8 healthy; `scripts/docker_smoke.py` 20/20 (site, gateway via /api, register → login → /me, quiz round, mystery question, kitchen order with egg set aside, published-port audit); account survives `down`/`up`; password-reset mail arrives in Mailpit; containers run as non-root with read-only roots
- ✅ Fixes found by the build: kitchen `requirements.txt` pinned `httpx==0.29.0` but crewai needs `~=0.28.1` (the venv really has 0.28.1) → corrected; `.dockerignore` no longer drops `services/mystery/data`
## Phase 16 — Player build (Windows/Linux) [10] ✅ (release v1.0.0: Windows and Linux bundles built and self-tested on GitHub Actions)
- ✅ `player/launcher.py`: first-run setup page (127.0.0.1, one-time token): practice model or own API key, **Test key** (provider's free `/models` call, key never echoed), optional SMTP + app password; empty secret fields keep saved values; values HTML-escaped
- ✅ Secure local storage: Windows DPAPI (current user); Linux 0600 file in 0700 folder. Player data outside the install folder (`%LOCALAPPDATA%\AIArcade`, `~/.local/share/ai-arcade`) → updates keep data
- ✅ Starts mystery, kitchen, quiz, gateway (one process, in-memory rate limiter, SQLite) and the Nuxt site on 127.0.0.1 only; fresh `INTERNAL_SECRET` per launch; site gets no secrets; only listed host variables reach the services
- ✅ No email → `MAIL_BACKEND=disabled` → password recovery off (verified: `/auth/config` false, `/auth/forgot` 503)
- ✅ Opens the browser; stops every service on Ctrl+C / window close; Windows Job Object kills children even if the launcher is force-killed (verified: `taskkill /F` → all 5 children gone); Linux `PR_SET_PDEATHSIG`
- ✅ Port choice skips anything answering on 127.0.0.1 **or ::1**, and the site URL uses 127.0.0.1 (bug found in testing: `localhost` resolved to another program's IPv6 listener on 3100)
- ✅ Fixed after a user run:
  - `--dev` started from a Python without the packages (base Anaconda) crashed mystery with `No module named 'langgraph'`. It now finds the project's Python itself (`ARCADE_CORE_PYTHON`, then `.venv`, then the conda env `arcade`) and names the problem if none has the packages.
  - After **Save**, the setup page went to a blank page. It now says the arcade is starting and will open in a new tab.
  - Re-verified: self-test 12/12, started from base Anaconda.
- ✅ `python player/launcher.py --self-test --dev` → 12/12 (setup saved, secrets encrypted, 5 processes up, reset off, register, login, quiz + mystery start, loopback only, all stopped, DB in data folder)
- ✅ `player/build.py`: python-build-standalone CPython 3.14 (core) + 3.13 (kitchen, quiz) and Node 26, each verified against the publisher's SHA-256 list; pip installs pinned run-time requirements (tests dropped); copies app code without tests/.env/db/logs; scans the bundle for developer data; writes `BUILD-INFO.json`, launchers (`AI-Arcade.exe` compiled from `player/windows/AIArcade.cs` with the C# compiler Windows ships, plus `AI-Arcade.cmd`; `ai-arcade` on Linux), README; zip / tar.gz; `--self-test` starts the finished bundle
- ✅ Start / applications menu (brief 10: "open from the Start or applications menu"): each normal start adds or refreshes "AI Arcade" for the current user only (Windows `.lnk` in the Start menu Programs folder via WScript.Shell; Linux `~/.local/share/applications/ai-arcade.desktop`, Terminal=true), always pointing at the folder it was started from; `--no-menu` skips it; self-test and `--dev` never touch it (tests create a real shortcut in a temp folder)
- ✅ Local Windows bundle built and self-tested 2026-12-05: 12/12. Found and fixed on the way: a local build copied developer `services/kitchen/traces/` (recorded prompts) into the bundle; `traces/` and `logs/` are now never copied and the bundle scan fails the build if any appear (test added)
- ✅ First GitHub release build failed on both OSes: mystery answered 500 to every request because a clean install pulled the new opentelemetry-api 1.46.0, which breaks FastAPI 0.165.1's telemetry (`get_logger()` signature). Pinned opentelemetry to the tested versions in all four requirement files (resolver dry-run: core/kitchen 1.45.3, quiz 1.45.2). The self-test now prints each service's log when a check fails, which is how this was found
- ✅ `.github/workflows/release.yml`: windows-latest + ubuntu-latest build → bundle self-test → artifact; tag `v*` attaches both to a release. Ran for tag `v1.0.0` on 2026-12-05: both builds passed the 12-step self-test and the release has `AI-Arcade-windows-x64.zip` (521 MB) and `AI-Arcade-linux-x64.tar.gz` (631 MB)
- ✅ `AI-Arcade.exe` (asked for 2026-12-07: players expect an .exe): a small C# start file with the arcade icon that runs the same launcher as `AI-Arcade.cmd`, passes arguments through, waits while the games stop on Ctrl+C, and tells the player to Extract All when files are missing. The Start-menu shortcut now points at it. On Windows the bundle self-test now starts through the exe. Local build 2026-12-07: 12/12 through the exe
- ✅ 22 tests (`player/tests`): secrets round-trip/encryption, setup validation, escaping, saved secrets never shown, setup server token, process settings, port skipping, asset selection, checksum parsing, requirement filtering, dev-data exclusion, menu entry, exe build and missing-files message
- ✅ Build and test the actual bundles on Windows and on Linux: done by `release.yml` (and locally on Windows), self-test 12/12 each
## Phase 17 — Documentation [10] ✅ (README cost section filled from the real report, 2026-12-04)
- ✅ `README.md`: overview, player install (links the latest release), first-run setup page, how to play each game, leaderboard rules with reasons, troubleshooting, cost per game, limitations, document index
- ✅ README cost: real measured numbers from `reports/cost_report_2026-12-04` (gpt-6-luna, 20 games per game), plus the one-change finding
- ✅ `DEVELOPING.md`: prerequisites, `.env` setup, folder map, dependency installation (one venv per framework), Docker and native start, every test command (paid runs marked), stopping (keep or wipe data), adding a game (10 steps + done-checklist), collaboration rules (fork/PR, branches, no push to `main`, tests + eval gate before each PR, never commit `.env`)
- ✅ `ARCHITECTURE.md`: Mermaid + text diagram, networks, service responsibilities, database tables, full endpoint list (checked against the code: body fields, limits, model-using routes), one click from browser to model and back, authentication flow, rate-limit flow with every rule, frontend↔backend integration, internal communication, failure table with the exact messages players see
- ✅ `SECURITY.md`: new sections for authentication security, password storage and JWT; Docker hardening evidence; known limits brought up to date (PostgreSQL/Redis now exercised in Docker)
- ✅ `HARNESS.md`, `PRODUCTION.md`: already had every required section (Phases 11 and 14)
- ✅ Fixes found while writing the docs:
  - The sign-in page now says "Password reset is off" when mail is off (before, it only hid the link).
  - The gateway now counts mystery room search as a model action (it calls the model for the room description) and no longer counts confirm (the verdict is code only). Gateway tests: 115 passed.
## Phase 18 — `arcade.json` [10.1] ✅ (verified against the Docker build)
- ✅ `arcade.json`: `web_url`, `health_path`, `register` + field map, `login` + field map, `logout_path`, `forgot`, `me_path`; per game `new`, `get`, `action`, `action_body`, `id_field`, `leaderboard`; `internal_urls` (8301–8303, the native dev ports); `eval_command`; `report_command`
- ✅ Prerequisites added:
  - Nuxt now forwards `GET /api/health`.
  - The quiz `POST /games` accepts an empty body (a random suggested topic), so the checker can start every game with no body.
- ✅ `scripts/check_arcade_json.py`: signs up a synthetic account and calls every declared endpoint the way a checker would (health, register, login, me, forgot, new/get/action/leaderboard per game, logout, me refused after logout), checks the internal URLs are unreachable from the host in Docker (`--docker`) or answer in native mode (`--native`), and that both commands' scripts exist
- ✅ Docker build (fresh volumes, practice model): **24/24 checks passed**, smoke test 20/20, then `down --volumes`
- 🟡 Machine-checkable files:
  - present: `arcade.json`, `docker-compose.yml`, `.env.example`, `README.md`, `DEVELOPING.md`, `ARCHITECTURE.md`, `HARNESS.md`, `SECURITY.md`, `PRODUCTION.md`, `report.py`, `evals/run.py`, `evals/cases/*.json` (≥ 20 each), `evals/results/2026-12-04.json`
  - **missing on purpose:** `reports/summary.json` and `reports/cost_report_<date>.csv|md`. They come only from the real benchmark (paid, needs approval). Practice outputs stay in `reports/practice/` and are not copied there, so no fabricated report is handed in

## Phase 19 — Immersive game upgrade (brief kept locally in `_not-for-github/arcade-immersive-upgrade/`) ✅ practice model; real model not run
- [x] Connection error diagnosed: the Nuxt proxy passed a broken or silent upstream NDJSON stream straight through, so a gateway drop gave a raw 500 or a stream that never ended; the browser's own "Cannot reach the arcade" also fired while a `nuxt dev` restarted. Fix: `safeStream()` in `frontend/server/utils/gateway.ts` ends a cut or idle stream with a themed `stream_broken`/`stream_idle` error event; `useApi` reports a broken read as `stream_broken` and words the offline message by `navigator.onLine` (5 new vitest cases; repro through a fake gateway)
- [x] Safe retry: `useMystery` remembers a failed move; "Try again" re-reads the game first, waits for a cut interrogation to finish on the server, and resends only if nothing was recorded. Verified in the browser: cut after the server answered → no second request, question charged once; failed before sending → resent exactly once. `useKitchen` and `useQuiz` re-read the job/game after a lost reply instead of sending twice
- [x] Shared overlay system: `GameDialogue`, `CharacterPortrait` (SVG, matches the 3D outfits), `SpeechBubble`, `TypeText` (skippable, reduced-motion aware), `GamePanel`, `CinematicOverlay`, `GameNotifications` + `useNotify`, `GameSettings` + `useGameSettings`, `useGameAudio` (Web Audio, nothing before a click, music off by default), `GameErrorBar`, `useEscStack` (Esc closes the top overlay; the in-game menu leaves it alone)
- [x] Midnight Mansion: full-stage scene; cast strip + click-to-question bottom interrogation (streamed reply, earlier answers, question ideas); room panel with search and discovery pop-ups (server clues only); case files panel; `EvidenceNotebook` (evidence, suspects, interviews, rooms, files, progress); draggable/keyboard `EvidenceBoard` with string links (saved per case on the device); accusation panel keeping the LangGraph pause/confirm; verdict cinematic with leaderboard
- [x] Fridge Wars: order ticket with ingredient cards and allergy chips; four crew characters whose lines are built only from the job (pantry report, recipe, nutrition, verdict) or its current stage; `CookingProgress` from the real stage/events with per-attempt scores; crew presentation then the dish cinematic (recipe, nutrition, critic, score, served/refused, all attempts). Backend: the progress hook now saves finished steps as they happen (backward compatible; new test `test_finished_steps_show_while_cooking`)
- [x] Quiz Showdown: host speech bubble, big question card with timer ring and four answer buttons (1–4), `QuizPodium` (panel picks and reasons only after the server's reveal), `AnimatedScoreboard`, final podium with winner, replay and leaderboard
- Not verified: real-model play of the new UI; screen-reader pass with a real screen reader; music/sound by ear (the test browser page was hidden, so audio and some animations were checked only through the DOM)

## Phase 20 — Model agnostic ✅ (tests; no paid call made, so no vendor was called for real)
- [x] `shared/model_providers.py`: one registry of model services (OpenAI, Anthropic, Gemini, Groq, Mistral, DeepSeek, OpenRouter, Ollama, other OpenAI-compatible) with each vendor's OpenAI-compatible endpoint. `resolve()` turns `LLM_PROVIDER`/`LLM_MODEL`/`LLM_API_KEY`/`LLM_BASE_URL` into the model, key and endpoint every framework uses; `real` still works (vendor from a `vendor/` model prefix or the base URL, else OpenAI); a matching `vendor/` prefix is removed (kept for OpenRouter); http only for this computer; no key for local Ollama
- [x] `shared/arcade.llm_settings()` uses it; new `real_model_settings()` for the eval judge
- [x] Fridge Wars: `crewai.LLM(..., custom_openai=True)` so a `claude-…`/`gemini-…` name no longer makes CrewAI look for a vendor SDK that is not installed (it did before). Midnight Mansion (`ChatOpenAI`) and Quiz Showdown (`openai` SDK) unchanged apart from receiving the resolved endpoint
- [x] Eval judge uses the same resolver (was hard-wired to OpenAI's URL); `report.py` real runs keep the vendor from `.env` (they forced `real`)
- [x] Player setup page: "Model service" picker, per-vendor placeholders, vendor-aware "Test key" (Anthropic key header), no key needed for local Ollama; the choice is saved and passed as `LLM_PROVIDER`
- [x] Tests: `shared/tests/test_model_providers.py` (11), kitchen client routing, player picker/save, report vendor pass-through
- Not verified: a real call to each vendor (needs keys and your approval for paid calls). JSON mode and temperature are dropped automatically by Quiz Showdown if a vendor refuses them; the other games send neither

## Test status

| Suite | Command | Result |
|---|---|---|
| shared | `python -m pytest shared/tests` | 33 passed (includes test_production; +11 model-provider tests, Phase 20) |
| harness guard | `python -m pytest harness/tests` | 43 passed |
| root (shared + harness + reporting + evals + gateway) | `python -m pytest` | 270 passed, 9 skipped (integration, opt-in; after Phase 20) |
| production logging/monitoring | `python -m pytest shared/tests/test_production.py` | 10 passed (fields, player_id, never-log, safety events in log, trace prune, IP truncation, monitor numbers/alerts/exit code/prune) |
| monitor on real local logs | `python scripts/monitor.py --hours 100000` | 4,944 lines read, numbers per game/model, no alerts, exit 0 |
| evals (harness tests) | `$env:ARCADE_INTEGRATION=1; python -m pytest evals/tests` | 43 passed (graders catch planted leaks/allergens/forged scores; live selection on the real services) |
| evals gate (practice model) | `python evals/run.py --model fake` | ALL GAMES PASS: 84 cases × 3 repeats, 933 calls, exit 0 |
| report (live, practice model) | `$env:ARCADE_INTEGRATION=1; python -m pytest reporting/tests` | 18 passed (live test starts the 3 real services) |
| report practice run | `python report.py --model fake --runs 20 --yes` | 60 games, 780 calls, 0 errors, 0 unmatched → `reports/practice/` |
| gateway accounts | `python -m pytest gateway/tests/test_accounts.py` | 42 passed |
| gateway sessions/limits | `python -m pytest gateway/tests/test_sessions.py` | 25 passed |
| gateway games/leaderboards | `python -m pytest gateway/tests/test_games.py` | 44 passed |
| gateway, all | `python -m pytest gateway/tests` | 115 passed, 7 skipped (after the Phase 17 route-flag fix) |
| `arcade.json` endpoints | `python scripts/check_arcade_json.py --url http://localhost:3400 --docker` (Docker build) | 24/24 |
| gateway end-to-end | `$env:ARCADE_INTEGRATION=1; python -m pytest gateway/tests/test_integration.py` | 7 passed (starts the 3 real services, practice model; includes the game-secret scan) |
| gateway response scan | `python -m pytest gateway/tests/test_response_scan.py` | 4 passed |
| audits | `npm audit` (frontend); `pip-audit -r <freeze> --no-deps --disable-pip` per env | 0 / 0 / 0 / 0 |
| HTTPS | `npm run start:https` + curl `--cacert` + Python ssl | TLS 1.3, 308 redirect, HSTS, Secure cookies (SECURITY.md §2) |
| Docker build | `docker compose up -d --build --wait` + `python scripts/docker_smoke.py` | 8/8 healthy, 20/20 smoke checks, data kept across down/up, reset mail in Mailpit |
| frontend | `cd frontend; npm test; npx nuxt typecheck; npx nuxt build` | 42 passed, typecheck clean, `nuxt build` OK (after the Phase 19 changes) |
| immersive browser run (Phase 19) | Nuxt dev + gateway + 3 services (practice model), in-app browser | all three games played to the end with the new overlays; safe retry (both cases), keyboard shortcuts, mobile width, one result per game on each board |
| frontend browser run | built Nuxt + gateway + 3 services, in-app browser | all three games played, boards, 429 countdown, fake score refused (see Phase 8) |
| 3D browser run | Nuxt dev + gateway + 3 services (practice model), in-app browser | lobby + every 3D action in all three games (see Phase 8b) |
| live smoke | `uvicorn gateway.main:app` + curl register | 201, secure cookie flags, JSON logs, no password in log |
| mystery | `cd services/mystery; python -m pytest` | 60 passed (26 harness; + request-ID/log test) |
| mystery live | `uvicorn mystery.main:app` + curl, kill, restart | 403 without secret, streamed tokens, paused accusation resumed after restart → won |
| kitchen | `cd services/kitchen; .venv\Scripts\python -m pytest` | 110 passed (Phase 20: + vendor routing test) (38 harness; + live-progress test) |
| kitchen live | `uvicorn kitchen.main:app` + curl | 403 without secret, cook → queued → served in background, clean JSON logs |
| quiz | `cd services/quiz; .venv\Scripts\python -m pytest` | 77 passed (24 harness; + optional-topic and real-adapter tests) |
| quiz live | `uvicorn quiz.main:app` + curl, 5 rounds | 403 without secret, no key in open round, finished 50 pts, duplicate answer 409 |

## Blockers
- ✅ Real cost report run 2026-12-04 (see Phase 12)
- ⛔ Real-model eval run waits for you (paid): `python evals/run.py --model real --judge` (≈ 933 game calls + judge, stops at $2.00). `.env` now has `LLM_PROVIDER=real` (checked by name/value class only). It writes `evals/results/<date>-real.json` (the real cost report is already done)
- ✅ Pushed to https://github.com/Samir-syazwan/AI-Arcade (2026-12-04)
- ✅ Wireshark HTTP-vs-HTTPS screenshots captured (`docs/security/`, SECURITY.md §2)
