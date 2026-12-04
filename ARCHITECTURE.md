# AI Arcade — architecture

## 1. System diagram

```mermaid
flowchart LR
  B["Browser<br/>Nuxt 4 single-page app"] -- "HTTPS or HTTP on 127.0.0.1<br/>/api/* with HttpOnly cookie" --> N["Nuxt server<br/>server/api/[...path].ts<br/>allow-list proxy"]
  subgraph edge["Docker network: edge (published 127.0.0.1:3100)"]
    N
  end
  subgraph app["Docker network: app"]
    G["Gateway (FastAPI)<br/>accounts · JWT · rate limits<br/>proxy · results · leaderboards"]
    M["mystery<br/>LangChain + LangGraph"]
    K["kitchen<br/>CrewAI Flow"]
    Q["quiz<br/>Google ADK"]
  end
  subgraph data["Docker network: data (internal, no internet)"]
    P[("PostgreSQL 17<br/>accounts, tokens, results")]
    R[("Redis 8<br/>rate-limit windows")]
    MP["Mailpit<br/>(SMTP; inbox on 127.0.0.1:8025)"]
  end
  N -- "allowed paths only<br/>cookie + X-Forwarded-For" --> G
  G -- "x-internal-secret, x-player-id, X-Request-ID" --> M & K & Q
  G --> P & R & MP
  M & K & Q -- "model calls via shared/logs.timed_model_call" --> LLM["Model (any vendor)<br/>practice (fake), OpenAI, Anthropic, Gemini, Ollama, ..."]
```

In plain text, for viewers without Mermaid:

```text
Browser ──/api/*──▶ Nuxt server (allow-list proxy) ──▶ Gateway ──┬──▶ mystery ──┐
  (HttpOnly cookie)   only published port, 127.0.0.1            ├──▶ kitchen ──┼──▶ model (fake or real)
                                                                ├──▶ quiz ─────┘
                                                                ├──▶ PostgreSQL (accounts, tokens, results)
                                                                ├──▶ Redis (rate limits)
                                                                └──▶ Mailpit / SMTP (reset mail)
```

| Network | Members | Why |
|---|---|---|
| `edge` | frontend | The only published service, bound to `127.0.0.1` |
| `app` (172.30.0.0/24) | frontend (fixed `172.30.0.10`), gateway, mystery, kitchen, quiz | Site → gateway → games. Outbound internet kept for a real model |
| `data` (internal) | gateway, PostgreSQL, Redis, Mailpit | Only the gateway touches storage. No internet access |

The **player build** has the same processes without Docker:

| Part | How it runs |
|---|---|
| Gateway, three games, Nuxt site | Started by `player/launcher.py` on free `127.0.0.1` ports |
| Database | SQLite in the player's data folder (instead of PostgreSQL) |
| Rate limits | In-memory windows (instead of Redis) |
| Email | The player's own SMTP, or none |

## 2. Service responsibilities

| Service | Owns | Never does |
|---|---|---|
| **Nuxt site** (`frontend/`) | Pages, 3D scenes, form checks for convenience, one proxy route (`server/api/[...path].ts`) that forwards an allow-list of paths | Decide anything. Hold a secret. Let page JavaScript read the session cookie |
| **Gateway** (`gateway/`) | Accounts (register, sign-in, sign-out, reset, change, delete), Argon2id hashes, JWT access + rotating refresh tokens, every rate limit, the per-game route allow-list, forwarding with the player's public Game ID, recording results from service replies, leaderboards | Call a model. Accept a score from a page. Forward page cookies or headers to a game |
| **mystery** (`services/mystery/`) | The case, the sealed solution (read only by `case.judge`), the LangGraph game graph with a SQLite checkpointer (games survive restarts), suspects' replies (streamed), clues, the 12-question limit, the verdict | Let the model decide the verdict or see the solution |
| **kitchen** (`services/kitchen/`) | Ingredient and allergy rules, the CrewAI Flow (inspector → chef → code allergy check + nutritionist → critic), redo loop, background jobs in SQLite | Serve a dish that fails the allergy check or the pass mark |
| **quiz** (`services/quiz/`) | Question writer (own session), code shuffle and answer key, keyless panel (fact checker, host, 3 contestants) run in parallel, server timer, scoring | Show the key to any agent after the writer, or accept a late answer for points |
| **PostgreSQL** | Accounts, tokens, results | |
| **Redis** | Sliding-window counters | |
| **Mailpit** | Catches reset mail while developing | |

Shared code:

- `shared/arcade.py`: settings and the `from_gateway` check.
- `shared/logs.py`: JSON logs and `timed_model_call`, the one door every model call goes through. It handles logging,
  recording, budgets and traces.
- `shared/fake_model.py`: the practice model.
- `harness/guard.py`: input cleaning, untrusted-text wrapping, budgets and traces.

## 3. Database architecture

The gateway owns the main database: PostgreSQL in Docker, SQLite for native and player runs, through SQLAlchemy.

| Table | Columns | Notes |
|---|---|---|
| `users` | `id` (UUID), `email`, `username`, `game_id` (public 16-char ID), `password_hash` (Argon2id), `role`, `token_version`, `created_at` | Unique indexes on `lower(email)` and `lower(username)`. `token_version` bump = sign out everywhere |
| `reset_tokens` | `id`, `token_hash` (SHA-256), `user_id` → users, `expires_at` (30 min), `used_at` | Only the hash is stored; single use |
| `refresh_tokens` | `id`, `token_hash`, `user_id`, `family_id`, `token_version`, `expires_at` (7 days), `used_at`, `revoked_at` | Rotation; reusing a used token revokes the whole family |
| `revoked_tokens` | `jti`, `expires_at` | Access tokens signed out before they expire |
| `results` | `id`, `user_id`, `game`, `game_ref` (unique, `<game>:<id>`), `outcome`, `points`, `effort`, `created_at` | One row per finished game, written only by the gateway |

Deleting an account cascades to its tokens and results.

The game services keep their own state, separate from the gateway's database. Each identifies players only by the
public Game ID:

| Service | Storage |
|---|---|
| mystery | LangGraph SQLite checkpointer, one thread per game |
| kitchen | SQLite jobs table |
| quiz | In memory (open quizzes end on restart; results are already recorded) |

Leaderboards are computed from `results` on read. They are cached for 30 seconds, and a new result or an account
deletion clears the cache.

## 4. API endpoints

Every path below is what the browser calls on the Nuxt site. Nuxt forwards it unchanged to the gateway, and the
gateway forwards `/api/games/<game>/<rest>` to the game service as `/<rest>`. `{id}` is a 32-hex game ID. All bodies
are JSON. Every response is `Cache-Control: no-store`.

### Accounts (gateway)

| Method | Path | Body | Success | Limit |
|---|---|---|---|---|
| GET | `/api/health` | | 200 `{status}` | |
| GET | `/api/auth/config` | | 200 `{password_reset_enabled, rules}` | |
| POST | `/api/auth/register` | `email, username, password, password_again` | 201 | 10/h per IP |
| POST | `/api/auth/login` | `email, password` | 200 + cookies | 5 failures/15 min per IP+email |
| POST | `/api/auth/refresh` | | 200 + new cookies | |
| POST | `/api/auth/logout` | | 200, cookies cleared | |
| POST | `/api/auth/logout-all` | | 200, all sessions ended | |
| POST | `/api/auth/forgot` | `email` | 200 (same reply always); 503 `reset_off` without mail | 3/h per IP+email |
| POST | `/api/auth/reset` | `token, password, password_again` | 200, all sessions ended | |
| GET | `/api/me` | | 200 `{username, game_id, …}` | |
| POST | `/api/me/password` | `current_password, new_password, new_password_again` | 200 | 10/15 min |
| POST | `/api/me/username` | `current_password, username` | 200 | 10/15 min |
| POST | `/api/me/delete` | `password` | 200 | 10/15 min |
| GET | `/api/leaderboard/{mystery\|kitchen\|quiz}` | | 200 top 10 + your rank | 60/min |

### Games (gateway → service)

Every row needs sign-in. Rows marked **model** count against the daily budget of 300 model actions per player.

| Game | Method | Path | Body | Notes |
|---|---|---|---|---|
| all | GET | `/api/games/<game>/health` | | Service health through the gateway |
| mystery | POST | `/api/games/mystery/games` | | 201 new case (`id`). New-game limit 10/h |
| mystery | GET | `/api/games/mystery/games/{id}` | | State; poll limit 120/min |
| mystery | POST | `/api/games/mystery/games/{id}/ask` | `suspect, question` | **model** |
| mystery | POST | `/api/games/mystery/games/{id}/ask/stream` | `suspect, question` | **model**, NDJSON word stream |
| mystery | POST | `/api/games/mystery/games/{id}/search` | `room` | **model** (room description; fixed text if the model fails). Clues are placed by code |
| mystery | POST | `/api/games/mystery/games/{id}/files` | `query` | **model** (only when a passage matches) |
| mystery | POST | `/api/games/mystery/games/{id}/accuse` | `suspect, weapon` | Pauses for "Are you sure?" |
| mystery | POST | `/api/games/mystery/games/{id}/confirm` | `confirm` | Code decides the verdict (no model call) |
| kitchen | POST | `/api/games/kitchen/games` | | 201 empty game (`id`) |
| kitchen | GET | `/api/games/kitchen/games/{id}` | | Job status and progress (polled) |
| kitchen | POST | `/api/games/kitchen/games/{id}/cook` | `ingredients[], allergies[]` | **model**, 202 queued |
| quiz | GET | `/api/games/quiz/topics` | | Suggested topics |
| quiz | POST | `/api/games/quiz/games` | `topic` (optional) | **model**, 201 game with round 1 open |
| quiz | GET | `/api/games/quiz/games/{id}` | | State, never the key while a round is open |
| quiz | POST | `/api/games/quiz/games/{id}/answer` | `choice` (0–3) | Scored by code against the server timer |
| quiz | POST | `/api/games/quiz/games/{id}/next` | | **model**, opens the next round |

Anything else returns 404 before any service is called. `POST /api/leaderboard/*` returns 405. `arcade.json` maps
these endpoints for the automatic checker; `scripts/check_arcade_json.py` exercises every one.

## 5. Request lifecycle: one click

Example: the player asks a suspect a question in Midnight Mansion.

1. **Browser.** `useMystery.ask()` calls `POST /api/games/mystery/games/{id}/ask/stream` with
   `{"suspect":"s1","question":"…"}` on the **same origin** as the page. The browser attaches the `arcade_access`
   cookie (HttpOnly, SameSite=Lax, Secure on HTTPS). Page JavaScript never sees it.
2. **Nuxt server** (`server/api/[...path].ts`):
   - checks the method and path against its allow-list (`server/utils/gateway.ts`);
   - builds new headers from scratch: only `arcade_*` cookies, `Origin`, `Content-Type`, and `X-Forwarded-For` = the
     socket's IP (a client's own `X-Forwarded-For` is trusted only from `NUXT_TRUSTED_PROXIES`);
   - drops the query string and caps the body at 64 KB;
   - forwards to the gateway with a 90-second timeout.
3. **Gateway middleware:**
   - assigns an `X-Request-ID`;
   - refuses a foreign `Origin` on unsafe methods (403);
   - trusts `X-Forwarded-For` only from `TRUSTED_PROXIES` (in Docker, the site's fixed address `172.30.0.10`);
   - adds the security headers.
4. **Gateway route:**
   - verifies the JWT (signature, `alg`, expiry, claims, `jti` not revoked, `ver` equal to the player's
     `token_version`, player exists), or returns 401;
   - matches the path against the mystery allow-list (or 404);
   - checks the body is JSON and at most 16 KB;
   - takes the `action` rate limit and one daily model action, or returns 429 with `Retry-After`.
5. **Forward.** The gateway calls `http://mystery:8000/games/{id}/ask/stream`. It sends only the body plus
   `x-internal-secret`, `x-player-id` (the player's public Game ID, taken from the token) and `X-Request-ID`. It never
   sends the page's cookies.
6. **Game service:**
   - `from_gateway` checks the secret in constant time (403 otherwise);
   - the game is loaded by ID and must belong to that player (404 otherwise);
   - code checks the question limit and length, then cleans the text;
   - the suspect node wraps the question in an unclosable `<question>` block and calls the model through
     `timed_model_call`, which checks the budget, logs, records and traces;
   - words stream back as NDJSON;
   - an output check retracts any "case solved" claim;
   - the new state is saved in the checkpointer.
7. **Back.** The gateway streams the bytes through. If a final `state` event carries a `result`, the gateway validates
   it and records it once. Nuxt streams through too, relaying any `Set-Cookie`. The page shows the reply word by word
   and updates the question meter.

Kitchen works the same way, except that `cook` returns 202 at once and the page polls `GET …/games/{id}` while the
background job runs. Quiz answers are plain JSON: code scores the player's choice against the stored key and the
server-side timer.

## 6. Authentication flow

```text
register ─▶ validate (email, username rules, password 10–256, not common, matches confirmation)
          ─▶ Argon2id hash (random salt) ─▶ users row ─▶ 201  (no session yet)
login    ─▶ login limiter (failures per IP+email, checked before verifying)
          ─▶ user lookup + Argon2id verify (dummy hash when the email is unknown: same timing, one generic error)
          ─▶ access JWT (HS256, 15 min; claims sub, iat, exp, jti, role, ver) + refresh token (random, 7 days, hash stored)
          ─▶ both set as HttpOnly, SameSite=Lax cookies (Secure when COOKIE_SECURE=true)
request  ─▶ access cookie verified on every call (section 5, step 4)
expired  ─▶ the page gets 401 ─▶ useApi makes one shared silent POST /api/auth/refresh ─▶ refresh token rotated
          ─▶ request retried once; a reused refresh token revokes its whole family ─▶ back to /login
logout   ─▶ access jti revoked + refresh family revoked + cookies cleared
logout-all / password reset / password change ─▶ token_version + 1 ─▶ every older token refused
forgot   ─▶ same reply whether or not the email exists; mail sent in a background task with a link
            /reset-password#token=… (fragment: never sent to a server); 30 min, single use, only the SHA-256 stored
```

CSRF protection:

- SameSite=Lax cookies;
- JSON-only bodies;
- an `Origin` allow-list (`ALLOWED_ORIGINS`) on every unsafe method.

## 7. Rate-limit flow

```text
request ─▶ choose rule + key ─▶ sliding window over the last N seconds
              Redis: one Lua script (ZREMRANGEBYSCORE old entries, ZCARD, ZADD if under the limit, EXPIRE) - atomic,
                     shared by all workers
              Player build: in-memory twin with the same rules (one process)
        ─▶ under the limit: continue
        ─▶ over: 429 {"error":{"code":"rate_limited","message":"Too many attempts. Try again in N seconds."}} + Retry-After: N
                 the page shows a live countdown and re-enables the button when it reaches 0
```

| Rule | Limit | Key |
|---|---|---|
| login | 5 **failures** / 15 min (cleared on success) | IP + email |
| register | 10 / hour | IP |
| forgot | 3 / hour | IP + email |
| action (game move) | 30 / min | player |
| new_game | 10 / hour | player |
| poll (game state) | 120 / min | player |
| leaderboard | 60 / min | player |
| account changes | 10 / 15 min | player |
| daily model actions | 300 / day (`DAILY_MODEL_ACTIONS`) | player |

The IP comes from the socket, or from `X-Forwarded-For` only when the request came from a trusted proxy, so a client
cannot dodge a limit by inventing that header.

## 8. Frontend-to-backend integration

- **One route.** The browser talks only to its own origin. Every API call is `/api/...`, handled by one Nuxt server
  route that forwards to the gateway (`NUXT_GATEWAY_URL`, default `http://127.0.0.1:8300`; `http://gateway:8000` in
  Docker). The site runs as a single-page app (`ssr: false`), so nothing private is rendered on the server.
- **Two allow-lists.** Nuxt's list (`frontend/server/utils/gateway.ts`) mirrors the gateway's (`gateway/proxy.py` plus
  the account routes). A path missing from either is refused, by Nuxt with 404 before any network call, or by the
  gateway.
- **The cookie.** It is set by the gateway, relayed by Nuxt's `Set-Cookie` passthrough, and stored by the browser for
  the site's origin. It is HttpOnly, so XSS cannot read it. Nuxt forwards only cookies named `arcade_*`.
- **Composables.** `useApi` turns every reply into `{ok, data, error}`:
  - it shows the error message from the one error shape `{error: {code, message}}`;
  - it handles 429 with a countdown;
  - on 401 it tries one silent refresh, then goes to `/login` with a notice.

  `useMystery`, `useKitchen`, `useQuiz` and `useLeaderboard` build on it.
- **Game overlays.** Each game page is a full-window 3D scene with overlays on top (`GameDialogue`, `GamePanel`,
  `CinematicOverlay`, `SpeechBubble`, `GameNotifications`). Character lines are server text or a plain statement of the
  job's stage; portraits are SVG drawn from `utils/portraits.ts`, the same looks as the 3D figures.
- **Broken streams.** The Nuxt route wraps NDJSON replies in `safeStream()`: a cut or silent upstream ends with one
  `stream_broken`/`stream_idle` error event instead of a hang. The mystery page's "Try again" re-reads the game before
  resending, so a move the server already finished is never sent twice.
- **Display only.** Scores, verdicts and timers come from the server. The quiz countdown on screen is cosmetic; the
  server decides "late".

## 9. Internal service communication

- **Who may call a game.** Only the gateway. In Docker the games publish no port and sit on the `app` network;
  natively and in the player build they listen on `127.0.0.1` only.
- **Proof.** Every request carries `x-internal-secret` (`INTERNAL_SECRET`, at least 32 random bytes; a fresh one per
  player-build launch), checked in constant time by `shared.arcade.from_gateway`. A request without it gets 403, which
  the gateway reports as a misconfiguration (502), never passed on.
- **Identity.** `x-player-id` is the public Game ID from the verified token. Services never see emails, usernames or
  account IDs.
- **Tracing.** `X-Request-ID` travels gateway → service → every `model_call` log line, so one click can be followed
  across services.
- **Results.** Only in service replies (`result {game_ref, outcome, points, effort}`). The gateway checks:
  - the game prefix;
  - that the ID matches the path;
  - that the outcome is allowed;
  - that points are at most the game's maximum, and are integers rather than booleans.

  It stores each result once per `game_ref`.
- **Timeouts.**

  | Hop | Timeout |
  |---|---|
  | Gateway → service | 60 s |
  | Nuxt → gateway | 90 s |
  | Each model call | `LLM_TIMEOUT_SECONDS` (30 s) |

## 10. Failure handling

| What fails | What the code does | What the player sees |
|---|---|---|
| Rate limit hit | 429 + `Retry-After`, nothing forwarded | "Too many attempts. Try again in N seconds." with a live countdown |
| Not signed in or session expired | 401; one silent refresh | Back to sign-in with "Your session ended. Please sign in again." if the refresh fails |
| Daily model budget used up | 429 `daily_budget` before any model call | "You have used today's AI budget. Come back tomorrow." |
| Model slow | After a few seconds the page shows "The AI is taking longer than usual: hang on, or try again in a moment." The model call times out at 30 s, the service returns 503 and the game state is unchanged | A friendly error. The same action can be retried; nothing is lost and no question is used up |
| Model error or invalid output | Bounded retry (one), then 503 (mystery, quiz) or job `failed` (kitchen). Nothing is served or scored | "The AI is unavailable right now, try again." Quiz replays the round with the scoreboard unchanged |
| Per-game budget exceeded | `BudgetExceeded` (a model error) → same as above | The game stops making calls; a message says the limit was reached |
| Game service down | Gateway 503 `game_unavailable`; the other games keep working | "That game is not available right now. The other games still work." |
| Game service slow | Gateway 504 after 60 s (Nuxt's own limit is 90 s) | "The game took too long to answer. Try again." |
| Game service bug (5xx) | Gateway 502 with a generic message; no traceback forwarded; the error is logged with the request ID | "The game ran into a problem. Try again." (developers find the request ID in the logs) |
| Gateway down | Nuxt 503 | An error notice that the server is unavailable |
| Unsafe or forged input | 400/422 with a cleaned message (input never echoed); logged as `request_rejected` | What to fix, for example "Questions are at most 200 characters" |
| Allergy check fails | Kitchen refuses the dish | "Refused: contains <allergen>" |
| Database or Redis down | Gateway health check fails and requests that need storage fail with a generic error (no details leaked); Docker keeps PostgreSQL and Redis on `restart: unless-stopped` | A generic error notice; try again later |
