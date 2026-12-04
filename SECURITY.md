# AI Arcade — security

What protects the players, how each rule from brief section 4.4 is met, and the evidence. Every result
below was produced on this machine against the project's own local stack with synthetic accounts. Items
that still need doing are marked **TODO**.

Last checked: 4 December 2026.

## 1. Who talks to whom

```
Browser ──HTTPS (TLS 1.3)──▶ Nuxt 4 server (localhost:3100) ──HTTP, loopback only──▶ gateway (127.0.0.1:8300)
            ▲ HTTP :3180 only answers 308 → HTTPS                                      │ x-internal-secret
                                                                                       ▼ + x-player-id
                                                          mystery :8301 · kitchen :8302 · quiz :8303 (127.0.0.1)
```

| Boundary | Protection |
|---|---|
| Browser → Nuxt | HTTPS only; HSTS; plain HTTP redirected; session in `Secure; HttpOnly; SameSite=Lax` cookies |
| Nuxt → gateway | Fixed allow-list of (method, path); headers rebuilt from scratch; query strings dropped; body ≤ 64 KB |
| Gateway → games | Allow-list per game; shared internal secret (constant-time compare); player ID taken from the token, never from the page |
| Games | Listen on `127.0.0.1` only; refuse any call without the secret (403) |

The page never talks to the gateway or a game directly, and never sees a token, a secret or an answer key.

## 2. HTTPS: the Nuxt option

The brief allows Caddy ≥ 2.11.9 (`reverse_proxy` only) **or Nuxt's own HTTPS**. We use **Nuxt HTTPS**:
fewer moving parts, and nothing extra to install on a player's computer.

| Piece | File | What it does |
|---|---|---|
| Certificate | [`scripts/make_dev_cert.py`](scripts/make_dev_cert.py) | Makes a local root CA and one server certificate for `localhost`, `arcade.localhost`, `127.0.0.1`, `::1` into `runtime/certs/` (git-ignored) |
| HTTPS server | [`frontend/scripts/serve-https.mjs`](frontend/scripts/serve-https.mjs) | Starts the built Nuxt server with TLS (`NITRO_SSL_CERT`/`NITRO_SSL_KEY`) and a plain-HTTP listener that only sends `308` to the HTTPS address |
| HSTS | [`frontend/server/middleware/hsts.ts`](frontend/server/middleware/hsts.ts) | `Strict-Transport-Security: max-age=31536000; includeSubDomains` on every HTTPS response |
| Development | `npm run dev:https` | Nuxt dev server with the same certificate |
| Secure cookies | `COOKIE_SECURE=true` (gateway) | Adds `Secure` to both session cookies and HSTS to gateway replies |

**Why the local root is safe to trust on your own computer.** It carries a *critical* name constraint:
it can only vouch for `localhost`, `*.localhost`, `127.0.0.1` and `::1`, so a certificate it signed for
any real site would be rejected. Its private key only exists in memory while the script runs and is
never written to disk, so no one can sign anything else with it later. Re-running the script makes a new
root (remove the old one).

**Trusting the root (optional, for a browser without warnings).** Run it yourself and approve the
Windows prompt; it adds the certificate to *your* user's trusted roots only:

```powershell
certutil -user -addstore Root runtime\certs\arcade-dev-root.pem
```

Remove it later with `certmgr.msc` → Trusted Root Certification Authorities → "AI Arcade local root …".

**Why not Caddy (recorded anyway).** We checked Caddy's advisories before choosing (GitHub Security
Advisories, 4 Dec 2026): the latest release is **2.11.9** (5 Nov 2026), and every advisory listed is
fixed in 2.11.8 or earlier (`file_server`, `rewrite`, `file` matcher, `php_fastcgi`, `forward_auth`,
admin API, hop-by-hop headers). If Caddy is used later, pin 2.11.9 or newer and use only `reverse_proxy`.

### Verified (4 Dec 2026, built Nuxt on `https://localhost:3443` because a dev server held 3100)

| Check | Result |
|---|---|
| Page over HTTPS, verified against our root (`curl --cacert`) | `200` |
| Same request **without** our root | refused, curl exit 60 (untrusted certificate) |
| Independent check with Python/OpenSSL | `TLSv1.3`, `TLS_AES_256_GCM_SHA384`, subject `localhost` |
| `http://localhost:3180/games/quiz` | `308 → https://localhost:3443/games/quiz` |
| Response headers | `Strict-Transport-Security: max-age=31536000; includeSubDomains`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, CSP `frame-ancestors 'none'` |
| Sign-up cookies | `arcade_access=…; HttpOnly; Max-Age=900; Path=/; SameSite=lax; Secure` and `arcade_refresh=…; HttpOnly; Max-Age=604800; Path=/; SameSite=lax; Secure` |
| Request with `Origin: http://localhost:3443` (plain-http origin) | `403` |
| Mystery turn over HTTPS with streaming | 36 NDJSON events (35 tokens + final state) |

Windows' own TLS (Schannel) cannot check revocation for a local CA without a CRL, so curl ran with
`--ssl-revoke-best-effort`; the certificate chain itself was still verified against our root.

### The network capture (done 4 Dec 2026, Wireshark + Npcap on the loopback adapter)

The brief asks for proof that the password is readable over HTTP and not over HTTPS. Both screenshots
below are real captures of a sign-in with a throwaway demo account, shown with *Follow → TCP Stream*:

- **HTTP** (`scripts\dev.ps1`): `POST /api/auth/login` and the body `{"email":"demo@example.test","password":"Demo-123"}`
  are readable as plain text. (The demo account was not registered, so the gateway answered `401`; the
  point is that the password crossed the network readable.) One line was blacked out afterwards: the
  browser's `Cookie:` header, which carried cookies of other apps running on `localhost` (browsers share
  cookies across ports), not part of the arcade.
- **HTTPS** (`scripts\dev.ps1 -Https`): the same stream is only TLS 1.3 encrypted bytes; no request
  line, email or password can be read. *Follow → TLS Stream* refuses, because Wireshark has no keys.

How to repeat it:

1. Install Wireshark from https://www.wireshark.org/download.html. In the installer keep **Npcap** ticked,
   with "Support loopback traffic" on.
2. Open Wireshark, double-click **Adapter for loopback traffic capture**, and type the display filter
   `tcp.port == 3100`.
3. **HTTP:** `powershell -ExecutionPolicy Bypass -File scripts\dev.ps1`, open `http://localhost:3100`, sign in
   with a test account. In Wireshark find `POST /api/auth/login`, right-click → *Follow → HTTP Stream*:
   the password is readable. Screenshot → `docs/security/wireshark-http.png`.
4. Close the arcade windows (`powershell -ExecutionPolicy Bypass -File scripts\dev-stop.ps1`).
5. **HTTPS:** `powershell -ExecutionPolicy Bypass -File scripts\dev.ps1 -Https` (builds the site, then serves
   `https://localhost:3100`). Restart the Wireshark capture, sign in at `https://localhost:3100`: only
   `TLSv1.3` *Application Data*, no readable password (*Follow → TLS Stream* shows only scrambled bytes).
   Screenshot → `docs/security/wireshark-https.png`.

![HTTP capture: password readable](docs/security/wireshark-http.png)
![HTTPS capture: only TLS application data](docs/security/wireshark-https.png)

## 3. Brief 4.4, rule by rule

| Rule | How | Evidence |
|---|---|---|
| HTTPS for anything that crosses a network | Nuxt TLS + HTTP→HTTPS redirect + HSTS | Section 2 |
| Safe cookies | `HttpOnly`, `SameSite=Lax`, `Secure` under HTTPS; page JS sees no cookie | Section 2; browser check `document.cookie === ""` (TASKS.md, Phase 8) |
| Nothing secret in an address | Passwords, tokens and emails go in JSON bodies or cookies; the reset token is in the URL **fragment** (`#token=`), never sent to a server, and the reset page removes it from the address bar | `test_no_secret_in_a_url`; `test_accounts.py` reset tests |
| Responses carry only what the page needs | A full tour of every gateway route is recorded and scanned for passwords, Argon2/refresh/reset hashes, the reset token, the internal and JWT secrets, a model key, another player's email, stack traces, and the error shape | `gateway/tests/test_response_scan.py` (and a planted-leak test proving the scanner can fail) |
| … the killer, the quiz key | Real services, played through the gateway: no `killer`/`solution`, no suspect's hidden secret, no `correct`/`picks` in an open quiz round, no internal secret, no traceback | `gateway/tests/test_integration.py::test_game_secrets_never_reach_the_page` |
| No caching of private data | `Cache-Control: no-store` on every gateway and `/api` answer | `test_private_answers_are_not_cached` |
| Between services | Games bind `127.0.0.1`, need the internal secret; a wrong secret becomes a generic 502 for the player | `test_services_refuse_direct_calls`, `test_wrong_secret_is_a_gateway_problem` |
| No home-made crypto | TLS only; no request encryption in the page | — |
| Know the limit | Whatever is sent to the browser is visible to that player, so game secrets are never sent at all | Section 4 |

## 4. Authentication, password storage and JWT (brief 4.1–4.2)

### Authentication security

- **Registration:**
  - The email is trimmed, validated and lowercased.
  - The username is 3–20 characters of `[A-Za-z0-9_]`; reserved and offensive names are refused.
  - The password is 10–256 characters, must not be a common password or the email or username, and is typed twice.
  - Uniqueness is enforced case-insensitively by database indexes.
- **Sign-in:**
  - One generic error for an unknown email or a wrong password.
  - An unknown email still runs an Argon2 verify against a dummy hash, so both take similar time.
  - 5 failures per 15 minutes per IP + email give 429, checked **before** the password is verified.
- **Recovery:**
  - The same reply whether or not the account exists.
  - A random single-use token, valid 30 minutes; only its SHA-256 is stored.
  - The link puts the token in the URL fragment.
  - The mail is sent after the response, so timing reveals nothing.
  - A reset ends every session.
  - Without mail configured, recovery is off: `/auth/forgot` returns 503 `reset_off` and the sign-in page says
    "Password reset is off".
- **Account changes** (password, username, delete) need the current password and have their own limit.
- **Not built:** email verification and TOTP (the brief's optional extra).

### Password storage

- **Argon2id** (`argon2-cffi`, library defaults) with a random salt per password; verification is constant-time.
- The test reads the stored value back and checks three things: it starts `$argon2id$`, the password is not inside
  it, and two accounts with the same password have different hashes.
- No route returns a password or hash; the response scan below checks every route. Passwords are never logged:
  planted in a test and searched for in the log.

### JWT security

- **Signing:**
  - HS256 only, with a secret of at least 32 bytes from `.env` (the gateway refuses to start with a shorter one).
  - Verification pins the algorithm, so `alg=none` and other algorithms are refused.
- **Claims:**
  - `sub` (account ID), `iat`, `exp` (15 minutes), `jti`, `role`, `ver`.
  - Nothing private in the payload.
- **Refused:** tampered, wrong secret, other algorithm, expired, missing claim, revoked `jti`, old token version,
  deleted player. All tested in `test_sessions.py`.
- **Refresh tokens:**
  - Random values, 7 days; only the hash is stored.
  - Rotated on every use; reusing an old one revokes the whole family.
- **Ending sessions:** sign-out revokes the `jti` and the refresh family. Sign out everywhere, a password change or a
  reset bumps `token_version`.
- **Cookies:** tokens travel only in `HttpOnly; SameSite=Lax` cookies, plus `Secure` under HTTPS. The page never
  handles a token.

### Other controls (brief 4.1–4.3, Phase 10 list)

| Control | Where | Tests |
|---|---|---|
| Passwords hashed with Argon2id, per-password salt, constant-time verify; dummy hash for unknown emails so timing matches | `gateway/accounts.py` | `test_accounts.py` (42) |
| One generic sign-in error; forgot-password always says the same thing | `gateway/accounts.py` | `test_accounts.py` |
| JWT HS256 only (≥ 32-byte secret), claims `sub iat exp jti role ver`; access 15 min; refresh rotated, reuse revokes the family; revocation by `jti` and per-player token version | `gateway/security.py` | `test_sessions.py` (25) |
| Rate limits (sliding window; Redis or single-process memory), 429 + `Retry-After`; the page shows a live countdown | `gateway/limits.py`, `frontend/app/components/ErrorNotice.vue` | `test_sessions.py`, `test_games.py` |
| Client IP for limits: `X-Forwarded-For` trusted only from our own proxy, right-most entry only (gateway trusts Nuxt; Nuxt trusts nothing unless `NUXT_TRUSTED_PROXIES` is set) | `gateway/limits.py`, `frontend/server/utils/gateway.ts` | `test_sessions.py`, `frontend/tests/gateway.test.ts`; spoofed header did not bypass the sign-in lock (manual curl) |
| CSRF: `SameSite=Lax`, JSON-only bodies, Origin allow-list on unsafe methods (`ALLOWED_ORIGINS`) | `gateway/middleware.py` | foreign Origin → 403 (curl via Nuxt) |
| CORS: none. No `Access-Control-Allow-*` headers anywhere; the browser only calls its own origin | — | — |
| Server-side validation: Pydantic bodies with caps, game rules in code, results validated before recording | gateway + services | per-service tests |
| Resource ownership: another player's game answers 404 | each service | `test_other_players_games_look_missing` |
| Safe errors: one shape `{"error":{"code","message"}}`; validation errors name fields, never echo input; 500s say "Something went wrong." | `gateway/errors.py` | `test_response_scan.py` |
| No unrestricted proxy: two allow-lists (Nuxt and gateway), fixed upstreams, no user-controlled URLs | `frontend/server/utils/gateway.ts`, `gateway/proxy.py` | `gateway.test.ts`, `test_games.py` |
| The page can never post a score | no such route; results come only from game-service replies | `test_page_cannot_post_a_score` |
| Secrets only in `.env` (git-ignored); `.env.example` has names, no values; logs redact secret-looking fields | `.gitignore`, `shared/logs.py` | `shared/tests` |
| Page security headers: `X-Frame-Options DENY`, `nosniff`, `Referrer-Policy no-referrer`, `Permissions-Policy`, CSP `frame-ancestors 'none'; base-uri 'self'; object-src 'none'; form-action 'self'` | `frontend/nuxt.config.ts` | curl (Section 2) |

### Docker build hardening (Phase 15, verified 4 Dec 2026)

| Control | How | Evidence |
|---|---|---|
| Only the site and the Mailpit inbox are published, on `127.0.0.1` | `docker-compose.yml` `ports` | `docker_smoke.py` reads `docker compose ps`: gateway, games, PostgreSQL and Redis publish nothing |
| Storage network has no internet | `data` network `internal: true` | compose file |
| Non-root, read-only root filesystems, `no-new-privileges`, `cap_drop: ALL` | every service | `docker compose exec … id` showed uid 10001 / node |
| Gateway trusts `X-Forwarded-For` only from the site's fixed address `172.30.0.10` | `TRUSTED_PROXIES` | compose file; uvicorn `--no-proxy-headers` |
| Internal ports not reachable from the host | — | `check_arcade_json.py --docker`: 127.0.0.1:8301–8303 refused |
| No secrets in images | `.dockerignore` drops `.env`, data, logs, traces, venvs | image build |

## 5. Dependency audits (4 Dec 2026)

### `npm audit` (frontend)

| Step | Result |
|---|---|
| First run | 10 findings: **1 high** (`tar` < 8.0.0, many symlink/PAX issues) and 9 moderate, all from one `minimatch` 10.2.6 under `nitropack → archiver → readdir-glob` |
| Where they were | Build tooling only (`@vercel/nft → @mapbox/node-pre-gyp → tar`; `archiver`). The built server (`.output/server/node_modules`) contains none of them |
| npm's suggestion | `npm audit fix --force` = downgrade Nuxt to 4.6.3, which has its own advisories. **Not taken** |
| What we did | `overrides` in `frontend/package.json`: `tar` → 8.1.2, `readdir-glob > minimatch` → 11.0.10; lockfile regenerated |
| After | **`found 0 vulnerabilities`**; `vitest` 35 passed, `nuxt typecheck` clean, `nuxt build` OK |

### `pip-audit` 2.10.1 (exact frozen versions of each environment, `--no-deps --disable-pip`)

| Environment | Packages | Result |
|---|---|---|
| gateway + mystery (conda `arcade`) | 168 | No known vulnerabilities found |
| kitchen (`services/kitchen/.venv`) | 128 | No known vulnerabilities found |
| quiz (`services/quiz/.venv`) | 60 | No known vulnerabilities found |

No package was skipped (no local or URL installs).

### Advisory pages read (GitHub Security Advisories, 2026 entries)

| Project | We run | Latest relevant fix | Status |
|---|---|---|---|
| Nuxt | 4.7.1 | 4.7.0 (encoded-slash bypass, dev-server runtime-config exposure, payload route rules) | ✅ |
| Nitro | nitropack 2.14.0 | 2.13.6 (cache key sharing, proxy scope bypass, open redirect) | ✅ (we use no `redirect`/`proxy`/`cache` route rules) |
| h3 | 1.15.11 | 1.15.9 (serveStatic double-decoding, SSE injection) | ✅ |
| FastAPI | 0.165.1 | 0.163.2 (quadratic parameter parsing DoS) | ✅ |
| Starlette | 1.10.0 | 1.3.1 (form limits, StaticFiles UNC on Windows, Host header) | ✅ |
| Uvicorn | 0.55.0 | none listed | ✅ |
| PyJWT | 2.15.1 | 2.15.0 (JWK recursion, OKP keys); 2.14.0 (non-canonical signatures) | ✅ |
| LangChain core | 1.9.0 | 1.3.9 / 1.4.6 (file-search path traversal), 1.3.3 (deserialization) | ✅ |
| LangGraph | 1.2.25, checkpoint-sqlite 3.1.3, sdk 0.4.14 | checkpoint 3.1.1 (namespace prefix), sdk 0.4.6 | ✅ |
| CrewAI | 1.15.49 | 1.15.44 (callback deserialization), 1.15.29 (LanceDB filter injection) | ✅ (we use no CrewAI memory) |
| Google ADK | 2.16.0 | none listed | ✅ |
| SQLAlchemy | 2.1.9 | none listed | ✅ |

## 6. Known limits and what production needs

- The in-memory rate limiter is single-process only (the player build). The Docker build uses
  `RATE_LIMIT_BACKEND=redis`.
- PostgreSQL 17 and Redis 8 are now running in the Docker build. Register, login, `/me`, all three games, reset mail
  and data surviving a restart passed against them (`scripts/docker_smoke.py` 20/20,
  `scripts/check_arcade_json.py` 24/24). The unit suites still run on SQLite and fakeredis; the limiter's 429 has not
  been triggered against the real Redis.
- The Docker build serves plain HTTP on `127.0.0.1` only. Use the Nuxt HTTPS option (section 2) or a TLS proxy
  before exposing it to a network.
- The player build serves plain HTTP on `127.0.0.1`. Traffic never leaves the computer, so there is no network
  segment to capture. Its secrets are stored with DPAPI (Windows) or a 0600 file (Linux).
- The player bundles are not code-signed (not yet built either; see TASKS.md, Phase 16).
- A real deployment needs a public certificate (ACME) instead of the local root, and HTTPS between
  machines if the games ever run elsewhere.
- No automated browser end-to-end test yet (Playwright); the browser checks were manual.

## 7. Reporting a problem

This is a student project. Report security issues privately to the repository owner, not in a public issue.
