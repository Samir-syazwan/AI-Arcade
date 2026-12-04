"""Smoke test of the running Docker build, from the outside, like a player's browser.

    python scripts/docker_smoke.py [--url http://localhost:3100]

Uses only the standard library. Creates one synthetic account with a random throwaway email
(smoke-<random>@example.com, a reserved domain that receives no mail) and password. Then it checks:
  1. the site answers, and the gateway answers through the site's /api proxy
  2. register -> login -> /me (Secure flags are not expected on plain HTTP)
  3. one quiz round, one mystery question, one kitchen order through the site
  4. only the site and Mailpit's inbox publish ports, both on 127.0.0.1 (read from docker compose ps)
Exit code 0 only when every check passes. Model: whatever the stack runs (fake by default).
"""
from __future__ import annotations

import argparse
import http.cookiejar
import json
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.request


def make_client(base: str):
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))

    def call(method: str, path: str, body: dict | None = None) -> tuple[int, dict | str]:
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(base + path, data=data, method=method,
                                     headers={"content-type": "application/json", "origin": base})
        try:
            with opener.open(req, timeout=120) as r:
                raw = r.read().decode()
                status = r.status
        except urllib.error.HTTPError as e:
            raw, status = e.read().decode(), e.code
        try:
            return status, json.loads(raw)
        except ValueError:
            return status, raw

    return call


def published_ports(compose_args: list[str]) -> dict[str, list[dict]]:
    """service -> its published ports, as docker compose reports them."""
    out = subprocess.run(["docker", "compose", *compose_args, "ps", "--format", "json"],
                         capture_output=True, text=True, check=True).stdout
    rows = [json.loads(line) for line in out.splitlines() if line.strip()]
    if len(rows) == 1 and isinstance(rows[0], list):  # older compose prints one JSON array
        rows = rows[0]
    return {r["Service"]: [p for p in (r.get("Publishers") or []) if p.get("PublishedPort")] for r in rows}


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--url", default="http://localhost:3100")
    p.add_argument("--env-file", default=None, help="the env file the stack was started with, if not .env")
    args = p.parse_args()
    base = args.url.rstrip("/")
    call = make_client(base)
    results: list[tuple[str, bool, str]] = []

    def check(name: str, ok: bool, detail: str = "") -> bool:
        results.append((name, ok, detail))
        print(f"  {'ok ' if ok else 'BAD'} {name}{(' - ' + detail) if detail and not ok else ''}")
        return ok

    print(f"Smoke test of {base}")
    status, _ = call("GET", "/")
    check("site serves the page", status == 200, str(status))
    status, body = call("GET", "/api/auth/config")
    check("gateway answers through the site", status == 200 and "rules" in str(body), str(body)[:120])

    email = f"smoke-{secrets.token_hex(6)}@example.com"
    password = secrets.token_urlsafe(18)
    status, body = call("POST", "/api/auth/register",
                        {"email": email, "username": f"smoke{secrets.token_hex(3)}", "password": password,
                         "password_again": password})
    check("register", status == 201, f"{status} {str(body)[:160]}")
    status, body = call("POST", "/api/auth/login", {"email": email, "password": password})
    check("login", status == 200, f"{status} {str(body)[:160]}")
    status, me = call("GET", "/api/me")
    check("current user", status == 200 and isinstance(me, dict) and "game_id" in str(me), f"{status} {str(me)[:160]}")

    status, game = call("POST", "/api/games/quiz/games", {"topic": "Space"})
    ok = check("quiz: new game opens round 1", status == 201 and isinstance(game, dict) and game.get("current"),
               f"{status} {str(game)[:160]}")
    if ok:
        status, after = call("POST", f"/api/games/quiz/games/{game['id']}/answer", {"choice": 0})
        check("quiz: answer scored", status == 200 and "last_round" in after, f"{status} {str(after)[:160]}")

    status, game = call("POST", "/api/games/mystery/games")
    ok = check("mystery: new game", status == 201 and isinstance(game, dict), f"{status} {str(game)[:160]}")
    if ok:
        status, after = call("POST", f"/api/games/mystery/games/{game['id']}/ask",
                             {"suspect": "s1", "question": "Where were you at eleven?"})
        check("mystery: suspect answers", status == 200 and after.get("questions_used") == 1, f"{status} {str(after)[:160]}")

    status, game = call("POST", "/api/games/kitchen/games")
    ok = check("kitchen: new game", status == 201 and isinstance(game, dict), f"{status} {str(game)[:160]}")
    if ok:
        status, _ = call("POST", f"/api/games/kitchen/games/{game['id']}/cook",
                         {"ingredients": ["rice", "eggs", "spinach"], "allergies": ["egg"]})
        final: dict = {}
        end = time.time() + 180
        while status == 202 and time.time() < end:
            _, final = call("GET", f"/api/games/kitchen/games/{game['id']}")
            if isinstance(final, dict) and final.get("status") in {"served", "refused", "failed"}:
                break
            time.sleep(1)
        check("kitchen: dish decided, egg set aside",
              final.get("status") in {"served", "refused"} and any(s.get("item") == "eggs" for s in final.get("pantry", {}).get("set_aside", [])),
              str(final)[:200])

    pubs = published_ports(["--env-file", args.env_file] if args.env_file else [])
    check("all 8 containers listed", len(pubs) == 8, str(sorted(pubs)))
    for service in ("gateway", "mystery", "kitchen", "quiz", "postgres", "redis"):
        check(f"{service} publishes no port", not pubs.get(service), str(pubs.get(service)))
    for service in ("frontend", "mailpit"):
        check(f"{service} published on 127.0.0.1 only",
              bool(pubs.get(service)) and all(p.get("URL") in ("127.0.0.1",) for p in pubs[service]), str(pubs.get(service)))

    failed = [n for n, ok, _ in results if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
