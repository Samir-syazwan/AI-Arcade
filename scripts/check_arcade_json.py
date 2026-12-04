"""Check that every endpoint declared in arcade.json works on a running arcade (the grader's first steps).

    python scripts/check_arcade_json.py                          # uses web_url from arcade.json
    python scripts/check_arcade_json.py --url http://localhost:3400

Creates one synthetic account (random @example.com address and password), then:
health, register, login, me, forgot (200 when mail is on, 503 "reset_off" when it is off),
and for each game: new (empty body), get, action with action_body, id_field, leaderboard;
then logout and checks /me is refused. Also checks internal_urls are NOT reachable when the
stack runs in Docker (pass --docker), or are reachable /health when it runs natively (--native).
Standard library only. Exit 0 only when every check passes.
"""
from __future__ import annotations

import argparse
import http.cookiejar
import json
import secrets
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--url", default=None)
    where = p.add_mutually_exclusive_group()
    where.add_argument("--docker", action="store_true", help="internal URLs must be unreachable")
    where.add_argument("--native", action="store_true", help="internal URLs must answer /health")
    args = p.parse_args()
    spec = json.loads((ROOT / "arcade.json").read_text(encoding="utf-8"))
    base = (args.url or spec["web_url"]).rstrip("/")
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    fails = []

    def call(method, path, body=None):
        req = urllib.request.Request(base + path, json.dumps(body).encode() if body is not None else None, method=method,
                                     headers={"content-type": "application/json", "origin": base})
        try:
            with opener.open(req, timeout=120) as r:
                return r.status, json.loads(r.read().decode() or "null")
        except urllib.error.HTTPError as e:
            raw = e.read().decode()
            try:
                return e.code, json.loads(raw)
            except ValueError:
                return e.code, raw

    def check(name, ok, detail=""):
        print(f"  {'ok ' if ok else 'BAD'} {name}" + (f" - {str(detail)[:160]}" if not ok else ""))
        if not ok:
            fails.append(name)

    print(f"Checking arcade.json against {base}")
    s, b = call("GET", spec["health_path"])
    check(f"GET {spec['health_path']}", s == 200, (s, b))
    email, pw = f"check-{secrets.token_hex(5)}@example.com", secrets.token_urlsafe(16)
    f = spec["register"]["fields"]
    s, b = call("POST", spec["register"]["path"], {f["email"]: email, f["username"]: "check" + secrets.token_hex(3),
                                                    f["password"]: pw, f["again"]: pw})
    check(f"POST {spec['register']['path']}", s == 201, (s, b))
    f = spec["login"]["fields"]
    s, b = call("POST", spec["login"]["path"], {f["email"]: email, f["password"]: pw})
    check(f"POST {spec['login']['path']}", s == 200, (s, b))
    s, b = call("GET", spec["me_path"])
    check(f"GET {spec['me_path']}", s == 200, (s, b))
    s, b = call("POST", spec["forgot"]["path"], {spec["forgot"]["field"]: email})
    check(f"POST {spec['forgot']['path']} (200, or 503 reset_off without mail)",
          s == 200 or (s == 503 and isinstance(b, dict) and b.get("error", {}).get("code") == "reset_off"), (s, b))
    for game, g in spec["games"].items():
        s, b = call("POST", g["new"])
        gid = b.get(g["id_field"]) if isinstance(b, dict) else None
        check(f"{game}: POST new -> {g['id_field']}", s == 201 and gid, (s, b))
        if not gid:
            continue
        s, b = call("GET", g["get"].replace("{id}", gid))
        check(f"{game}: GET state", s == 200 and b.get(g["id_field"]) == gid, (s, b))
        s, b = call("POST", g["action"].replace("{id}", gid), g["action_body"])
        check(f"{game}: POST action", s in (200, 202), (s, b))
        s, b = call("GET", g["leaderboard"])
        check(f"{game}: GET leaderboard", s == 200, (s, b))
    s, b = call("POST", spec["logout_path"])
    check(f"POST {spec['logout_path']}", s in (200, 204), (s, b))
    s, _ = call("GET", spec["me_path"])
    check("me refused after logout", s == 401, s)
    for u in spec["internal_urls"]:
        try:
            with urllib.request.urlopen(u + "/health", timeout=2) as r:
                reachable = r.status == 200
        except (urllib.error.URLError, OSError):
            reachable = False
        if args.docker:
            check(f"{u} not reachable from the host (Docker)", not reachable)
        elif args.native:
            check(f"{u}/health answers (native)", reachable)
    for key in ("eval_command", "report_command"):
        script = spec[key].split()[1]
        check(f"{key}: {script} exists", (ROOT / script).exists())
    print(f"\n{'all checks passed' if not fails else str(len(fails)) + ' failed'}")
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
