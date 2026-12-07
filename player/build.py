"""Build the standalone Player bundle for the current OS (Windows x64 or Linux x64).

    python player/build.py                 # -> dist/AI-Arcade-<os>-x64/ and a .zip (Windows) or .tar.gz (Linux)
    python player/build.py --self-test     # ...then start the bundle with the practice model, check, stop

The bundle needs no installed Python, Node.js or Docker:

    AI-Arcade-<os>-x64/
      AI-Arcade.exe | ai-arcade         double-click / run this (Windows also keeps AI-Arcade.cmd, same thing)
      runtime/core      Python 3.14     gateway + Midnight Mansion + the launcher
      runtime/kitchen   Python 3.13     Fridge Wars (CrewAI)
      runtime/quiz      Python 3.13     Quiz Showdown (Google ADK)
      runtime/node      Node.js 26      the site
      site/             built Nuxt output
      app/              shared/, harness/, gateway/, services/ (no tests), player/launcher.py
      BUILD-INFO.json   exact runtime versions, sources and SHA-256 of every download

Downloads (cached in build/cache, each checked against the publisher's SHA-256 list before use):
  * CPython: python-build-standalone "install_only" builds (github.com/astral-sh/python-build-standalone),
    newest release that has both 3.14 and 3.13
  * Node.js: nodejs.org/dist/latest-v26.x
No developer data goes in: no .env, databases, logs, traces, reports, test accounts or tests.
Player data is never inside the bundle (see launcher.py), so a new bundle replaces an old one safely.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "build" / "cache"
PBS_API = "https://api.github.com/repos/astral-sh/python-build-standalone/releases?per_page=10"
NODE_BASE = "https://nodejs.org/dist/latest-v26.x/"
PYTHONS = {"core": "3.14", "kitchen": "3.13", "quiz": "3.13"}
REQUIREMENTS = {
    "core": ["gateway/requirements.txt", "services/mystery/requirements.txt"],
    "kitchen": ["services/kitchen/requirements.txt"],
    "quiz": ["services/quiz/requirements.txt"],
}
TEST_ONLY = re.compile(r"^(pytest|fakeredis)\b", re.I)
APP_DIRS = ["shared", "harness", "gateway", "services/mystery", "services/kitchen", "services/quiz"]
# traces/ and logs/ hold recorded prompts, replies and log lines from developer runs: never shipped.
EXCLUDE_NAMES = {"tests", "__pycache__", ".venv", "runtime", ".pytest_cache", "node_modules", "traces", "logs"}
EXCLUDE_SUFFIXES = {".db", ".db-wal", ".db-shm", ".log", ".pyc", ".pem"}
EXCLUDE_FILES = {".env", "pytest.ini"}


def platform_tag() -> tuple[str, str]:
    """(bundle OS name, python-build-standalone target triple)."""
    if os.name == "nt":
        return "windows", "x86_64-pc-windows-msvc"
    if sys.platform.startswith("linux"):
        return "linux", "x86_64-unknown-linux-gnu"
    raise SystemExit("The Player build is made for Windows x64 and Linux x64.")


# ---------------------------------------------------------------------------
# Downloads
# ---------------------------------------------------------------------------
def fetch(url: str, dest: Path | None = None) -> bytes | Path:
    req = urllib.request.Request(url, headers={"User-Agent": "ai-arcade-build", "Accept": "application/octet-stream, application/json"})
    with urllib.request.urlopen(req, timeout=300) as r:
        if dest is None:
            return r.read()
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(dest.suffix + ".part")
        with open(tmp, "wb") as fh:
            shutil.copyfileobj(r, fh)
        tmp.replace(dest)
        return dest


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def pick_python_assets(releases: list[dict], triple: str, minors: set[str]) -> tuple[dict, dict[str, dict]]:
    """Newest release with an install_only build of every wanted minor version for this platform."""
    for rel in releases:
        if rel.get("draft") or rel.get("prerelease"):
            continue
        found: dict[str, dict] = {}
        for asset in rel.get("assets", []):
            m = re.fullmatch(rf"cpython-(3\.\d+)\.(\d+)\+\d+-{re.escape(triple)}-install_only\.tar\.gz", asset["name"])
            if m and m.group(1) in minors:
                cur = found.get(m.group(1))
                if cur is None or int(m.group(2)) > cur["_patch"]:
                    found[m.group(1)] = {**asset, "_patch": int(m.group(2)), "version": f"{m.group(1)}.{m.group(2)}"}
        sums = next((a for a in rel.get("assets", []) if a["name"] == "SHA256SUMS"), None)
        if set(found) == minors and sums:
            return {"tag": rel["tag_name"], "sums": sums}, found
    raise SystemExit(f"No python-build-standalone release has {sorted(minors)} for {triple}.")


def parse_sums(text: str) -> dict[str, str]:
    """'<sha256>  <file name>' lines -> {file name: sha256}."""
    out = {}
    for line in text.splitlines():
        parts = line.strip().split()
        if len(parts) == 2 and re.fullmatch(r"[0-9a-f]{64}", parts[0]):
            out[parts[1].lstrip("*")] = parts[0]
    return out


def verified(url: str, name: str, expected: str) -> Path:
    path = CACHE / name
    if not path.exists() or sha256(path) != expected:
        print(f"  downloading {name}")
        fetch(url, path)
    actual = sha256(path)
    if actual != expected:
        path.unlink(missing_ok=True)
        raise SystemExit(f"Checksum mismatch for {name}: refusing to use it.")
    return path


def get_pythons(triple: str, info: dict) -> dict[str, Path]:
    releases = json.loads(fetch(PBS_API))
    rel, assets = pick_python_assets(releases, triple, set(PYTHONS.values()))
    sums = parse_sums(fetch(rel["sums"]["browser_download_url"]).decode())
    out = {}
    for minor, asset in assets.items():
        expected = sums.get(asset["name"])
        if not expected:
            raise SystemExit(f"{asset['name']} is not in the release's SHA256SUMS.")
        out[minor] = verified(asset["browser_download_url"], asset["name"], expected)
        info["python"][minor] = {"version": asset["version"], "release": rel["tag"], "file": asset["name"], "sha256": expected}
    return out


def get_node(os_name: str, info: dict) -> Path:
    sums = parse_sums(fetch(NODE_BASE + "SHASUMS256.txt").decode())
    suffix = "-win-x64.zip" if os_name == "windows" else "-linux-x64.tar.xz"
    name = next((n for n in sums if n.startswith("node-v26.") and n.endswith(suffix)), None)
    if not name:
        raise SystemExit("Node.js 26 build not found on nodejs.org.")
    info["node"] = {"version": name.split("-")[1], "file": name, "sha256": sums[name]}
    return verified(NODE_BASE + name, name, sums[name])


# ---------------------------------------------------------------------------
# Assembly
# ---------------------------------------------------------------------------
def extract(archive: Path, dest: Path, strip_first: bool = True) -> None:
    tmp = dest.with_name(dest.name + ".extract")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    if archive.suffix == ".zip":
        with zipfile.ZipFile(archive) as z:
            z.extractall(tmp)
    else:
        with tarfile.open(archive) as t:
            t.extractall(tmp, filter="data")
    inner = next(tmp.iterdir()) if strip_first and len(list(tmp.iterdir())) == 1 else tmp
    shutil.rmtree(dest, ignore_errors=True)
    shutil.move(str(inner), str(dest))
    shutil.rmtree(tmp, ignore_errors=True)


def run_requirements(files: list[str]) -> list[str]:
    """Pinned run-time requirements of a runtime (test-only packages dropped, duplicates merged)."""
    seen: dict[str, str] = {}
    for f in files:
        for line in (ROOT / f).read_text(encoding="utf-8").splitlines():
            line = line.split("#", 1)[0].strip()
            if not line or TEST_ONLY.match(line):
                continue
            name = re.split(r"[=<>\[!~ ]", line, maxsplit=1)[0].lower()
            seen.setdefault(name, line)
    return list(seen.values())


def runtime_python(dest: Path, os_name: str) -> Path:
    return dest / ("python.exe" if os_name == "windows" else "bin/python3")


def install_requirements(py: Path, reqs: list[str], work: Path) -> None:
    req_file = work / f"req-{py.parent.name}.txt"
    req_file.write_text("\n".join(reqs) + "\n", encoding="utf-8")
    subprocess.run([str(py), "-m", "pip", "install", "--no-warn-script-location", "--disable-pip-version-check",
                    "--no-cache-dir", "-r", str(req_file)], check=True)


def excluded(path: Path) -> bool:
    return (path.name in EXCLUDE_NAMES or path.name in EXCLUDE_FILES or path.suffix in EXCLUDE_SUFFIXES
            or path.name.startswith(".env"))


def copy_tree(src: Path, dest: Path) -> int:
    n = 0
    for item in src.rglob("*"):
        rel = item.relative_to(src)
        if any(excluded(Path(p)) for p in rel.parts) or excluded(item):
            continue
        target = dest / rel
        if item.is_dir():
            target.mkdir(parents=True, exist_ok=True)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item, target)
            n += 1
    return n


def csc_path() -> Path:
    """The C# compiler that ships with Windows (.NET Framework 4), also on GitHub's Windows runners."""
    windir = Path(os.environ.get("WINDIR", r"C:\Windows"))
    for fw in ("Framework64", "Framework"):
        csc = windir / "Microsoft.NET" / fw / "v4.0.30319" / "csc.exe"
        if csc.exists():
            return csc
    raise SystemExit("csc.exe (.NET Framework 4) not found: it is needed to build AI-Arcade.exe")


def build_exe(out: Path) -> Path:
    """Compile player/windows/AIArcade.cs into AI-Arcade.exe, with the arcade icon."""
    exe = out / "AI-Arcade.exe"
    src = ROOT / "player" / "windows"
    r = subprocess.run([str(csc_path()), "/nologo", "/optimize+", "/target:exe", "/platform:anycpu",
                        f"/win32icon:{src / 'ai-arcade.ico'}", f"/out:{exe}", str(src / "AIArcade.cs")],
                       capture_output=True, text=True, check=False)
    if r.returncode != 0 or not exe.exists():
        raise SystemExit("Building AI-Arcade.exe failed:\n" + r.stdout + r.stderr)
    return exe


def write_launchers(out: Path, os_name: str) -> None:
    if os_name == "windows":
        build_exe(out)
        (out / "AI-Arcade.cmd").write_text(
            '@echo off\r\ntitle AI Arcade\r\n"%~dp0runtime\\core\\python.exe" -u "%~dp0app\\player\\launcher.py" %*\r\n'
            'if errorlevel 1 pause\r\n', encoding="ascii")
    else:
        sh = out / "ai-arcade"
        sh.write_text('#!/bin/sh\nhere=$(cd "$(dirname "$0")" && pwd)\n'
                      'exec "$here/runtime/core/bin/python3" -u "$here/app/player/launcher.py" "$@"\n', encoding="ascii")
        sh.chmod(0o755)


def build_site(skip: bool) -> Path:
    fe = ROOT / "frontend"
    if not skip:
        npm = shutil.which("npm") or "npm"
        subprocess.run([npm, "ci"], cwd=fe, check=True, shell=os.name == "nt")
        subprocess.run([npm, "run", "build"], cwd=fe, check=True, shell=os.name == "nt")
    output = fe / ".output"
    if not (output / "server" / "index.mjs").exists():
        raise SystemExit("frontend/.output is missing: build the site first (npm run build).")
    return output


def scan_for_dev_data(out: Path) -> list[str]:
    """Anything that must never ship: env files, databases, keys, logs, traces of developer runs."""
    bad = []
    for p in out.rglob("*"):
        if not p.is_file() or "site-packages" in p.parts or "node_modules" in p.parts:
            continue  # third-party package files (e.g. test certificates shipped by a library)
        rel = p.relative_to(out)
        dev_folder = "app" in rel.parts and ({"traces", "logs"} & set(rel.parts))
        if p.name == ".env" or p.suffix in {".db", ".pem", ".log"} or p.name.startswith(".env.") or dev_folder:
            bad.append(str(rel))
    return bad


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Build the Player bundle for this OS.")
    p.add_argument("--out", type=Path, default=ROOT / "dist")
    p.add_argument("--skip-site-build", action="store_true", help="use the existing frontend/.output")
    p.add_argument("--no-archive", action="store_true")
    p.add_argument("--self-test", action="store_true", help="start the finished bundle (practice model), check, stop")
    args = p.parse_args(argv)
    os_name, triple = platform_tag()
    out = args.out / f"AI-Arcade-{os_name}-x64"
    work = ROOT / "build" / "work"
    work.mkdir(parents=True, exist_ok=True)
    info: dict = {"built": datetime.now(timezone.utc).isoformat(timespec="seconds"), "os": os_name, "python": {}}

    print("1/6 runtimes")
    pythons = get_pythons(triple, info)
    node = get_node(os_name, info)
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    for name, minor in PYTHONS.items():
        extract(pythons[minor], out / "runtime" / name)
    extract(node, out / "runtime" / "node")

    print("2/6 Python packages")
    for name, files in REQUIREMENTS.items():
        reqs = run_requirements(files)
        info.setdefault("packages", {})[name] = reqs
        install_requirements(runtime_python(out / "runtime" / name, os_name), reqs, work)

    print("3/6 site")
    shutil.copytree(build_site(args.skip_site_build), out / "site")

    print("4/6 app code")
    for d in APP_DIRS:
        copy_tree(ROOT / d, out / "app" / d)
    (out / "app" / "player").mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / "player" / "launcher.py", out / "app" / "player" / "launcher.py")
    write_launchers(out, os_name)
    shutil.copy2(ROOT / "player" / "README-PLAYER.txt", out / "README.txt")

    print("5/6 checks")
    bad = scan_for_dev_data(out)
    if bad:
        raise SystemExit("Developer data found in the bundle: " + ", ".join(bad[:10]))
    (out / "BUILD-INFO.json").write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")

    archive = None
    if not args.no_archive:
        print("6/6 archive")
        archive = shutil.make_archive(str(out), "zip" if os_name == "windows" else "gztar", out.parent, out.name)
        print(f"  {archive}")
    if args.self_test:
        # On Windows the self-test goes through AI-Arcade.exe, so the file players double-click is tested too.
        start = ([str(out / "AI-Arcade.exe")] if os_name == "windows" else
                 [str(runtime_python(out / "runtime" / "core", os_name)), "-u", str(out / "app" / "player" / "launcher.py")])
        code = subprocess.run(start + ["--self-test"]).returncode
        if code != 0:
            print("Bundle self-test FAILED")
            return code
        print("Bundle self-test passed")
    print(f"Done: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
