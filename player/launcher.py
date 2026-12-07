"""AI Arcade, Player build launcher.

Double-click AI-Arcade (Windows: AI-Arcade.exe, Linux: ./ai-arcade). The launcher:

  1. First run (or --setup): opens a local setup page (http://127.0.0.1:<port>/?t=<one-time token>).
     It asks for the model API key ("Test key" checks it with the provider's free /models call),
     and optionally an email account (SMTP + app password) for password-reset mails. Without
     email, password recovery is switched off. "Practice model" plays free, with no key.
  2. Starts the gateway, the three game services and the site on 127.0.0.1 only, and opens the
     browser. One gateway process, with the in-memory rate limiter and SQLite.
  3. Stops every service when the launcher closes (Ctrl+C, closing the window, or the process
     being killed: on Windows a Job Object, on Linux PR_SET_PDEATHSIG, ends the children too).

Player data (accounts, games, settings, logs) lives outside the install folder:
  Windows %LOCALAPPDATA%\\AIArcade      Linux $XDG_DATA_HOME/ai-arcade (default ~/.local/share/ai-arcade)
so replacing the install folder with a new version keeps everything. Secrets (API key, mail app
password, sign-in signing key) are encrypted for the Windows user with DPAPI. On Linux they are
in a file only the user can read (0600 in a 0700 folder).

    python player/launcher.py --dev              # from a checkout, using the developer environments
    python player/launcher.py --self-test --dev  # start everything (practice model), check, stop
"""
from __future__ import annotations

import argparse
import base64
import contextlib
import ctypes
import html
import http.cookiejar
import http.server
import json
import os
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

APP_NAME = "AI Arcade"
WINDOWS = os.name == "nt"
HERE = Path(__file__).resolve().parent
SITE_PORT_PREFERRED = 3100

# The model services the player can choose (standard library only, shipped in app/shared/).
sys.path.insert(0, str(HERE.parent))
from shared import model_providers as MP  # noqa: E402
HEALTH_TIMEOUT = 120


# ---------------------------------------------------------------------------
# Where things are
# ---------------------------------------------------------------------------
def data_dir() -> Path:
    if WINDOWS:
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        return base / "AIArcade"
    base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / "ai-arcade"


CORE_MODULES = ("fastapi", "uvicorn", "langgraph", "sqlalchemy", "argon2")


def has_modules(python: Path, modules=CORE_MODULES) -> bool:
    """True when this interpreter can import everything the gateway and Midnight Mansion need."""
    if not python.exists():
        return False
    code = "import importlib.util,sys; sys.exit(0 if all(importlib.util.find_spec(m) for m in sys.argv[1:]) else 1)"
    try:
        return subprocess.run([str(python), "-c", code, *modules], capture_output=True, timeout=60).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def find_core_python(root: Path) -> Path:
    """Developer checkout: the Python for the gateway and mystery. ARCADE_CORE_PYTHON wins; otherwise the
    project's .venv, then the conda env "arcade", then the Python running this script - the first one
    that has the packages. Falls back to the running Python (start-up then names the problem)."""
    if os.environ.get("ARCADE_CORE_PYTHON"):
        return Path(os.environ["ARCADE_CORE_PYTHON"])
    venv = "Scripts/python.exe" if WINDOWS else "bin/python"
    home = Path.home()
    candidates = [root / ".venv" / venv, Path(sys.executable)]
    for conda in ("anaconda3", "miniconda3", "miniforge3"):
        candidates.insert(-1, home / conda / "envs" / "arcade" / ("python.exe" if WINDOWS else "bin/python"))
    for c in candidates:
        if has_modules(c):
            return c
    return Path(sys.executable)


class Layout:
    """Interpreters, code and site of either the bundle or a developer checkout (--dev)."""

    def __init__(self, dev: bool):
        self.dev = dev
        exe = "python.exe" if WINDOWS else "bin/python3"
        if dev:
            self.root = HERE.parent
            venv = "Scripts/python.exe" if WINDOWS else "bin/python"
            self.core_py = find_core_python(self.root)
            self.kitchen_py = self.root / "services" / "kitchen" / ".venv" / venv
            self.quiz_py = self.root / "services" / "quiz" / ".venv" / venv
            self.node = Path(shutil.which("node") or "node")
            self.site = self.root / "frontend" / ".output" / "server" / "index.mjs"
            self.code = self.root
        else:
            self.root = HERE.parent  # <install>/app/player -> <install>/app
            install = self.root.parent
            self.core_py = install / "runtime" / "core" / exe
            self.kitchen_py = install / "runtime" / "kitchen" / exe
            self.quiz_py = install / "runtime" / "quiz" / exe
            self.node = install / "runtime" / "node" / ("node.exe" if WINDOWS else "bin/node")
            self.site = install / "site" / "server" / "index.mjs"
            self.code = self.root

    @property
    def install(self) -> Path:
        """The unpacked bundle folder (where AI-Arcade.exe / ai-arcade live)."""
        return self.root.parent

    def missing(self) -> list[str]:
        gone = [str(p) for p in (self.core_py, self.kitchen_py, self.quiz_py, self.node, self.site) if not p.exists()]
        if not gone and self.dev and not has_modules(self.core_py):
            gone.append(f"{self.core_py} has no gateway/mystery packages: install them "
                        "(see DEVELOPING.md section 4) or set ARCADE_CORE_PYTHON to the project's Python")
        return gone


# ---------------------------------------------------------------------------
# Settings and secrets
# ---------------------------------------------------------------------------
class _Blob(ctypes.Structure):
    _fields_ = [("cbData", ctypes.c_uint32), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _dpapi(data: bytes, protect: bool) -> bytes:
    """Windows DPAPI: only this Windows user on this computer can decrypt."""
    crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32
    buf = ctypes.create_string_buffer(data, len(data))
    blob_in = _Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    blob_out = _Blob()
    fn = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    ok = fn(ctypes.byref(blob_in), None, None, None, None, 0x1, ctypes.byref(blob_out))  # 0x1: no UI
    if not ok:
        raise OSError("Windows could not protect or read the saved secrets.")
    try:
        return ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        kernel32.LocalFree(blob_out.pbData)


class Store:
    """config.json (plain settings) and secrets.bin (DPAPI on Windows, 0600 file on Linux)."""

    def __init__(self, folder: Path):
        self.folder = folder
        folder.mkdir(parents=True, exist_ok=True)
        if not WINDOWS:
            os.chmod(folder, 0o700)
        self.config_file = folder / "config.json"
        self.secrets_file = folder / "secrets.bin"

    def load_config(self) -> dict:
        try:
            return json.loads(self.config_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def save_config(self, cfg: dict) -> None:
        _write_private(self.config_file, json.dumps(cfg, indent=2).encode())

    def load_secrets(self) -> dict:
        try:
            raw = self.secrets_file.read_bytes()
        except OSError:
            return {}
        data = _dpapi(base64.b64decode(raw), protect=False) if WINDOWS else raw
        return json.loads(data.decode())

    def save_secrets(self, values: dict) -> None:
        data = json.dumps(values).encode()
        _write_private(self.secrets_file, base64.b64encode(_dpapi(data, protect=True)) if WINDOWS else data)


def _write_private(path: Path, data: bytes) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)
    os.replace(tmp, path)


def is_configured(cfg: dict) -> bool:
    return bool(cfg.get("configured"))


# ---------------------------------------------------------------------------
# First-run setup page
# ---------------------------------------------------------------------------
SETUP_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><title>AI Arcade setup</title>
<meta name="viewport" content="width=device-width, initial-scale=1"><meta name="referrer" content="no-referrer">
<style>
body{font-family:system-ui,sans-serif;background:#0e0b1e;color:#ece8ff;margin:0;display:grid;place-items:center;min-height:100vh}
main{width:min(560px,92vw);background:#1a1533;border:1px solid #3a3160;border-radius:16px;padding:1.6rem 1.8rem;margin:2rem 0}
h1{margin:0 0 .3rem}fieldset{border:1px solid #3a3160;border-radius:12px;margin:1rem 0;padding:.8rem 1rem}
legend{padding:0 .4rem;color:#b9a8ff}label{display:block;margin:.55rem 0 .2rem;font-size:.92rem}
input,select{width:100%;box-sizing:border-box;padding:.55rem .6rem;border-radius:8px;border:1px solid #4a4078;background:#0e0b1e;color:inherit}
button{padding:.6rem 1rem;border-radius:10px;border:0;font-weight:700;cursor:pointer;background:#ff4fa3;color:#120a1f}
button.secondary{background:#2c2552;color:#ece8ff}.row{display:flex;gap:.6rem;align-items:center;flex-wrap:wrap}
.muted{color:#a79fc9;font-size:.85rem}#msg,#keymsg{min-height:1.2em;font-size:.9rem}.ok{color:#7dffb0}.bad{color:#ff8f8f}
</style></head><body><main>
<h1>AI Arcade</h1><p class="muted">First-run setup. Everything stays on this computer. Secrets are stored encrypted for your user account.</p>
<form id="f" autocomplete="off">
<fieldset><legend>Model</legend>
<label><input type="radio" name="provider" value="fake" style="width:auto" __FAKE__> Practice model: free, no key, fixed answers</label>
<label><input type="radio" name="provider" value="real" style="width:auto" __REAL__> My own model (any provider below)</label>
<div id="real">
<label for="vendor">Model service</label><select id="vendor" name="vendor">__VENDORS__</select>
<label for="model">Model name</label><input id="model" name="model" placeholder="gpt-4o-mini" value="__MODEL__">
<label for="base_url">Base URL <span class="muted">(empty = the service's usual address)</span></label><input id="base_url" name="base_url" placeholder="https://api.openai.com/v1" value="__BASE__">
<label for="api_key">API key <span class="muted">__KEYNOTE__</span></label><input id="api_key" name="api_key" type="password">
<div class="row" style="margin-top:.6rem"><button type="button" class="secondary" id="test">Test key</button><span id="keymsg"></span></div>
<p class="muted">Each game action makes model calls on your account. Built-in caps limit every game.</p>
</div></fieldset>
<fieldset><legend>Email for password reset (optional)</legend>
<p class="muted">Without email, "Forgot password" is switched off. Use an app password, not your normal password.</p>
<label for="mail_host">SMTP server</label><input id="mail_host" name="mail_host" placeholder="smtp.gmail.com" value="__MHOST__">
<label for="mail_port">Port</label><input id="mail_port" name="mail_port" placeholder="587" value="__MPORT__">
<label for="mail_username">Email address / user name</label><input id="mail_username" name="mail_username" value="__MUSER__">
<label for="mail_password">App password <span class="muted">__MAILNOTE__</span></label><input id="mail_password" name="mail_password" type="password">
</fieldset>
<div class="row"><button type="submit">Save and start the arcade</button><span id="msg"></span></div>
</form></main>
<script>
const T = new URLSearchParams(location.search).get('t');
const f = document.getElementById('f');
const V = __VENDOR_JSON__;
function sync(){ document.getElementById('real').style.display = f.provider.value === 'real' ? '' : 'none';
  const v = V[f.vendor.value] || {}; f.model.placeholder = v.model || ''; f.base_url.placeholder = v.base_url || 'https://...'; }
f.addEventListener('change', sync); sync();
function body(){ return Object.fromEntries(new FormData(f).entries()); }
async function post(path){ const r = await fetch(path, {method:'POST', headers:{'content-type':'application/json','x-setup-token':T}, body: JSON.stringify(body())}); return r.json(); }
document.getElementById('test').onclick = async () => {
  const m = document.getElementById('keymsg'); m.className=''; m.textContent = 'Testing...';
  const r = await post('/test-key'); m.className = r.ok ? 'ok' : 'bad'; m.textContent = r.message; };
f.onsubmit = async (e) => { e.preventDefault(); const m = document.getElementById('msg'); m.className=''; m.textContent='Saving...';
  const r = await post('/save'); m.className = r.ok ? 'ok' : 'bad'; m.textContent = r.message;
  if (r.ok) { document.querySelector('main').innerHTML = '<h1>Saved</h1><p>The arcade is starting. It opens in a new '
    + 'browser tab by itself when it is ready (usually 10 to 30 seconds). You can close this tab.</p>'
    + '<p style="opacity:.75;font-size:.9rem">If nothing opens, look at the AI Arcade window: it prints the address, or what went wrong.</p>'; } };
</script></body></html>"""


def test_key(provider: str, model: str, base_url: str, api_key: str, timeout: float = 15,
             vendor: str = "openai") -> tuple[bool, str]:
    """Check a key with the provider's model list (free: no tokens). Never echoes the key."""
    if provider != "real":
        return True, "The practice model needs no key."
    vendor = vendor if vendor in MP.PROVIDERS else "openai"
    if not api_key and MP.needs_key(vendor, base_url):
        return False, "Enter an API key first."
    try:
        endpoint = MP.resolve(vendor, model or "x", base_url, api_key)["LLM_BASE_URL"]
    except MP.ProviderError as exc:
        msg = str(exc)
        return False, "The base URL must start with https://." if "https://" in msg else msg
    url = endpoint + "/models"
    headers = {"User-Agent": "ai-arcade-player"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
        if vendor == "anthropic":  # Anthropic's model list reads its own key header
            headers.update({"x-api-key": api_key, "anthropic-version": "2023-06-01"})
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            ids = {m.get("id") for m in json.loads(r.read().decode()).get("data", []) if isinstance(m, dict)}
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            return False, "The provider rejected this key."
        return False, f"The provider answered HTTP {e.code}."
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return False, "Could not reach the provider. Check the base URL and your internet connection."
    if model and ids and model not in ids and model.split("/")[-1] not in ids:
        return True, f"Key works, but '{model}' is not in this account's model list."
    return True, "Key works."


def apply_setup(store: Store, form: dict) -> tuple[bool, str]:
    """Validate the form and save it. Empty secret fields keep the saved value."""
    provider = form.get("provider") if form.get("provider") in ("fake", "real") else "fake"
    old = store.load_secrets()
    api_key = (form.get("api_key") or "").strip() or old.get("llm_api_key", "")
    model = (form.get("model") or "").strip()
    vendor = form.get("vendor") if form.get("vendor") in MP.PROVIDERS else "openai"
    base_url = (form.get("base_url") or "").strip()
    if provider == "real":
        if not model or (not api_key and MP.needs_key(vendor, base_url)):
            return False, "A model name and an API key are needed (or choose the practice model)."
        try:
            MP.resolve(vendor, model, base_url, api_key or "x")
        except MP.ProviderError as exc:
            return False, str(exc).replace("LLM_BASE_URL", "The base URL")
    mail_host = (form.get("mail_host") or "").strip()
    mail_user = (form.get("mail_username") or "").strip()
    mail_pass = (form.get("mail_password") or "").strip() or old.get("mail_password", "")
    try:
        mail_port = int(form.get("mail_port") or 587)
    except ValueError:
        return False, "The mail port must be a number."
    email_on = bool(mail_host and mail_user and mail_pass)
    if mail_host and not email_on:
        return False, "For email, fill in the server, the address and the app password (or leave all empty)."
    cfg = {
        "configured": True,
        "model": {"provider": provider, "vendor": vendor, "name": model, "base_url": base_url},
        "email": {"enabled": email_on, "host": mail_host, "port": mail_port, "username": mail_user,
                  "from": f"AI Arcade <{mail_user}>" if email_on else ""},
    }
    store.save_secrets({**old, "llm_api_key": api_key if provider == "real" else old.get("llm_api_key", ""),
                        "mail_password": mail_pass if email_on else "",
                        "jwt_secret": old.get("jwt_secret") or secrets.token_urlsafe(48)})
    store.save_config(cfg)
    return True, "Saved. Starting the arcade..."


def render_setup(cfg: dict, sec: dict) -> str:
    m, e = cfg.get("model", {}), cfg.get("email", {})
    real = m.get("provider") == "real"
    fill = {
        "__FAKE__": "" if real else "checked", "__REAL__": "checked" if real else "",
        "__MODEL__": m.get("name", ""), "__BASE__": m.get("base_url", ""),
        "__KEYNOTE__": "(saved; leave empty to keep it)" if sec.get("llm_api_key") else "",
        "__MHOST__": e.get("host", ""), "__MPORT__": str(e.get("port", "") or ""), "__MUSER__": e.get("username", ""),
        "__MAILNOTE__": "(saved; leave empty to keep it)" if sec.get("mail_password") else "",
    }
    page = SETUP_PAGE
    for k, v in fill.items():
        page = page.replace(k, html.escape(v, quote=True))
    chosen = m.get("vendor") or "openai"
    options = "".join(f'<option value="{p.id}"{" selected" if p.id == chosen else ""}>{html.escape(p.label)}</option>'
                      for p in MP.PROVIDERS.values())
    vendors = {p.id: {"model": p.example_model, "base_url": p.base_url} for p in MP.PROVIDERS.values()}
    return page.replace("__VENDORS__", options).replace("__VENDOR_JSON__", json.dumps(vendors).replace("<", "\\u003c"))


def run_setup(store: Store, open_browser: bool = True, timeout: float | None = None) -> bool:
    """Serve the setup page until the player saves. Returns True when saved."""
    token = secrets.token_urlsafe(24)
    done = threading.Event()

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):  # no request logging (URLs carry the token)
            pass

        def _send(self, code: int, body: bytes, ctype: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            from urllib.parse import parse_qs, urlparse

            q = parse_qs(urlparse(self.path).query)
            if q.get("t", [""])[0] != token:
                return self._send(403, b"Open the link the launcher printed.", "text/plain")
            self._send(200, render_setup(store.load_config(), store.load_secrets()).encode(), "text/html; charset=utf-8")

        def do_POST(self):
            if self.headers.get("x-setup-token") != token or self.headers.get("Host", "").split(":")[0] not in ("127.0.0.1", "localhost"):
                return self._send(403, b'{"ok":false,"message":"Not allowed."}', "application/json")
            try:
                form = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length", 0)), 16384)) or b"{}")
            except ValueError:
                form = {}
            if self.path == "/test-key":
                key = (form.get("api_key") or "").strip() or store.load_secrets().get("llm_api_key", "")
                ok, msg = test_key(form.get("provider", ""), form.get("model", ""), form.get("base_url", ""), key,
                                   vendor=form.get("vendor", "openai"))
                out = {"ok": ok, "message": msg}
            elif self.path == "/save":
                ok, msg = apply_setup(store, form)
                out = {"ok": ok, "message": msg}
                if ok:
                    threading.Timer(0.5, done.set).start()
            else:
                return self._send(404, b'{"ok":false}', "application/json")
            self._send(200, json.dumps(out).encode(), "application/json")

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    url = f"http://127.0.0.1:{server.server_address[1]}/?t={token}"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(f"Setup page: {url}")
    if open_browser:
        webbrowser.open(url)
    try:
        saved = done.wait(timeout)
    finally:
        server.shutdown()
        server.server_close()
    return saved


# ---------------------------------------------------------------------------
# Processes
# ---------------------------------------------------------------------------
def in_use(port: int) -> bool:
    """Something already answers on this port, over IPv4 or IPv6 loopback ("localhost" may mean either)."""
    for family, addr in ((socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")):
        try:
            with socket.socket(family) as s:
                s.settimeout(0.3)
                if s.connect_ex((addr, port)) == 0:
                    return True
        except OSError:
            continue
    return False


def free_port(preferred: int | None = None) -> int:
    """A port free on 127.0.0.1 that nothing answers on via ::1 either."""
    candidates = ([preferred] if preferred else []) + [0] * 20
    for want in candidates:
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", want))
            except OSError:
                continue
            port = s.getsockname()[1]
        if not in_use(port):
            return port
    raise RuntimeError("No free local port found.")


class _JobLimits(ctypes.Structure):
    _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                ("LimitFlags", ctypes.c_uint32), ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", ctypes.c_uint32),
                ("Affinity", ctypes.c_size_t), ("PriorityClass", ctypes.c_uint32), ("SchedulingClass", ctypes.c_uint32)]


class _ExtLimits(ctypes.Structure):
    _fields_ = [("BasicLimitInformation", _JobLimits), ("IoInfo", ctypes.c_uint64 * 6),
                ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]


def _kill_on_close_job():
    """Windows: a job object that ends every assigned process when the launcher ends, however it ends."""
    k32 = ctypes.windll.kernel32
    k32.CreateJobObjectW.restype = ctypes.c_void_p
    job = k32.CreateJobObjectW(None, None)
    info = _ExtLimits()
    info.BasicLimitInformation.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    k32.SetInformationJobObject(ctypes.c_void_p(job), 9, ctypes.byref(info), ctypes.sizeof(info))
    return job


def _die_with_parent() -> None:  # pragma: no cover - Linux only, runs in the child
    with contextlib.suppress(Exception):
        ctypes.CDLL("libc.so.6").prctl(1, signal.SIGTERM)  # PR_SET_PDEATHSIG


class Arcade:
    def __init__(self, layout: Layout, store: Store, cfg: dict, sec: dict, data: Path, log=print):
        self.layout, self.store, self.cfg, self.sec, self.data, self.log = layout, store, cfg, sec, data, log
        self.procs: dict[str, subprocess.Popen] = {}
        self.ports: dict[str, int] = {}
        self.job = _kill_on_close_job() if WINDOWS else None
        self.site_url = ""

    def env_for(self) -> dict[str, str]:
        """The settings every process gets. Nothing is read from a .env file in the bundle."""
        m, e = self.cfg.get("model", {}), self.cfg.get("email", {})
        real = m.get("provider") == "real"
        site = self.site_url
        db = self.data / "db"
        db.mkdir(parents=True, exist_ok=True)
        env = {k: v for k, v in os.environ.items() if k in {"SYSTEMROOT", "WINDIR", "PATH", "TEMP", "TMP", "HOME",
                                                            "USERPROFILE", "LOCALAPPDATA", "APPDATA", "LANG", "TZ"}}
        env.update({
            "PYTHONPATH": os.pathsep.join([str(self.layout.code), str(self.layout.code / "services")]),
            "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1",
            "APP_ENV": "player",
            "INTERNAL_SECRET": secrets.token_hex(32),  # new for every launch, shared only with the children
            "JWT_SECRET": self.sec["jwt_secret"],
            "DATABASE_URL": f"sqlite:///{(db / 'arcade.db').as_posix()}",
            "MYSTERY_DB": str(db / "mystery.db"), "KITCHEN_DB": str(db / "kitchen.db"),
            "RATE_LIMIT_BACKEND": "memory",  # correct because there is exactly one gateway process
            "TRUSTED_PROXIES": "127.0.0.1,::1",
            "ALLOWED_ORIGINS": site,
            "SITE_URL": site, "COOKIE_SECURE": "false",
            "LOG_DIR": str(self.data / "logs"),
            "LLM_PROVIDER": (m.get("vendor") or "real") if real else "fake",
            "LLM_MODEL": m.get("name", "") if real else "",
            "LLM_API_KEY": self.sec.get("llm_api_key", "") if real else "",
            "LLM_BASE_URL": m.get("base_url", "") if real else "",
            "MAIL_BACKEND": "smtp" if e.get("enabled") else "disabled",  # disabled -> "Forgot password" is off
            "MAIL_HOST": e.get("host", ""), "MAIL_PORT": str(e.get("port", 587)),
            "MAIL_USERNAME": e.get("username", ""), "MAIL_PASSWORD": self.sec.get("mail_password", "") if e.get("enabled") else "",
            "MAIL_FROM": e.get("from", ""), "MAIL_USE_TLS": "true",
            "CREWAI_TRACING_ENABLED": "false", "OTEL_SDK_DISABLED": "true",
        })
        for game in ("mystery", "kitchen", "quiz"):
            env[f"{game.upper()}_URL"] = f"http://127.0.0.1:{self.ports[game]}"
        return env

    log_level = "warning"  # the self-test uses "info" so a failing start shows how far each service got

    def _spawn(self, name: str, cmd: list[str], env: dict, cwd: Path) -> None:
        logs = self.data / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        out = open(logs / f"{name}.console.log", "ab")
        kwargs: dict = {"cwd": cwd, "env": env, "stdout": out, "stderr": subprocess.STDOUT, "stdin": subprocess.DEVNULL}
        if WINDOWS:
            kwargs["creationflags"] = 0x08000000  # CREATE_NO_WINDOW
        else:
            kwargs["preexec_fn"] = _die_with_parent
        proc = subprocess.Popen(cmd, **kwargs)
        if self.job:
            ctypes.windll.kernel32.AssignProcessToJobObject(ctypes.c_void_p(self.job), ctypes.c_void_p(int(proc._handle)))
        self.procs[name] = proc

    def start(self) -> str:
        for name in ("mystery", "kitchen", "quiz", "gateway"):
            self.ports[name] = free_port()
        self.ports["site"] = free_port(SITE_PORT_PREFERRED)
        # 127.0.0.1, not "localhost": localhost may resolve to ::1, where another program can listen.
        self.site_url = f"http://127.0.0.1:{self.ports['site']}"
        env = self.env_for()
        uv = ["-m", "uvicorn", "--host", "127.0.0.1", "--no-proxy-headers", "--log-level", self.log_level]
        L = self.layout
        self._spawn("mystery", [str(L.core_py), *uv, "--port", str(self.ports["mystery"]), "mystery.main:app"], env, L.code)
        self._spawn("kitchen", [str(L.kitchen_py), *uv, "--port", str(self.ports["kitchen"]), "kitchen.main:app"], env, L.code)
        self._spawn("quiz", [str(L.quiz_py), *uv, "--port", str(self.ports["quiz"]), "quiz.main:app"], env, L.code)
        for game in ("mystery", "kitchen", "quiz"):
            self.wait_http(game, f"http://127.0.0.1:{self.ports[game]}/health")
        self._spawn("gateway", [str(L.core_py), *uv, "--port", str(self.ports["gateway"]), "gateway.main:app"], env, L.code)
        self.wait_http("gateway", f"http://127.0.0.1:{self.ports['gateway']}/api/health")
        site_env = {**env, "HOST": "127.0.0.1", "PORT": str(self.ports["site"]), "NITRO_HOST": "127.0.0.1",
                    "NITRO_PORT": str(self.ports["site"]), "NODE_ENV": "production",
                    "NUXT_GATEWAY_URL": f"http://127.0.0.1:{self.ports['gateway']}", "NUXT_TRUSTED_PROXIES": ""}
        for k in ("JWT_SECRET", "LLM_API_KEY", "MAIL_PASSWORD", "INTERNAL_SECRET", "DATABASE_URL"):
            site_env.pop(k, None)  # the site needs none of these
        self._spawn("site", [str(L.node), str(L.site)], site_env, L.site.parent)
        self.wait_http("site", f"{self.site_url}/")
        return self.site_url

    def wait_http(self, name: str, url: str, timeout: float = HEALTH_TIMEOUT) -> None:
        end = time.time() + timeout
        while time.time() < end:
            proc = self.procs[name]
            if proc.poll() is not None:
                raise RuntimeError(f"{name} stopped while starting (see {self.data / 'logs' / (name + '.console.log')})")
            try:
                with urllib.request.urlopen(url, timeout=2) as r:
                    if r.status == 200:
                        return
            except (urllib.error.URLError, OSError):
                pass
            time.sleep(0.3)
        raise RuntimeError(f"{name} did not start within {timeout:.0f}s")

    def stop(self) -> None:
        for proc in reversed(list(self.procs.values())):
            if proc.poll() is None:
                proc.terminate()
        for proc in self.procs.values():
            try:
                proc.wait(10)
            except subprocess.TimeoutExpired:
                proc.kill()

    def all_stopped(self) -> bool:
        return all(p.poll() is not None for p in self.procs.values())


# ---------------------------------------------------------------------------
# Self-test (used by the release workflow and by developers)
# ---------------------------------------------------------------------------
def self_test(layout: Layout, log=print) -> int:
    tmp = Path(tempfile.mkdtemp(prefix="arcade-player-test-"))
    store = Store(tmp)
    ok_setup, _ = apply_setup(store, {"provider": "fake"})
    arcade = Arcade(layout, store, store.load_config(), store.load_secrets(), tmp, log)
    arcade.log_level = "info"
    results = []

    def check(name, cond, detail=""):
        results.append(bool(cond))
        log(f"  {'ok ' if cond else 'BAD'} {name}{(' - ' + str(detail)[:160]) if detail and not cond else ''}")

    try:
        check("setup saved (practice model, no email)", ok_setup)
        check("secrets file is not plain JSON on Windows" if WINDOWS else "secrets file is owner-only",
              (not store.secrets_file.read_bytes().startswith(b"{")) if WINDOWS else (store.secrets_file.stat().st_mode & 0o077) == 0)
        url = arcade.start()
        check(f"all 5 processes started ({url})", all(p.poll() is None for p in arcade.procs.values()))
        jar = http.cookiejar.CookieJar()
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))

        def call(method, path, body=None):
            req = urllib.request.Request(url + path, json.dumps(body).encode() if body is not None else None, method=method,
                                         headers={"content-type": "application/json", "origin": url})
            try:
                with opener.open(req, timeout=60) as r:
                    return r.status, json.loads(r.read().decode() or "{}")
            except urllib.error.HTTPError as e:
                return e.code, {}

        status, conf = call("GET", "/api/auth/config")
        check("password reset is off without email", status == 200 and conf.get("password_reset_enabled") is False, conf)
        status, _ = call("POST", "/api/auth/forgot", {"email": "someone@example.com"})
        check("forgot password refused (503)", status == 503, status)
        email, pw = f"player-{secrets.token_hex(4)}@example.com", secrets.token_urlsafe(16)
        status, _ = call("POST", "/api/auth/register", {"email": email, "username": "selftest" + secrets.token_hex(2),
                                                         "password": pw, "password_again": pw})
        check("register", status == 201, status)
        status, _ = call("POST", "/api/auth/login", {"email": email, "password": pw})
        check("login", status == 200, status)
        status, game = call("POST", "/api/games/quiz/games", {"topic": "Space"})
        check("quiz game starts", status == 201 and game.get("current"), status)
        status, game = call("POST", "/api/games/mystery/games")
        check("mystery game starts", status == 201, status)
        listening = [p for name, p in arcade.ports.items()]
        check("services listen on 127.0.0.1 only", all(_only_loopback(p) for p in listening))
    except Exception as exc:  # report, then stop everything
        check("start", False, f"{type(exc).__name__}: {exc}")
    finally:
        arcade.stop()
    check("every process stopped", arcade.all_stopped())
    check("data folder holds the database", (tmp / "db" / "arcade.db").exists())
    if not all(results):  # show why: the end of each service's console log (no secrets are logged)
        for f in sorted((tmp / "logs").glob("*.console.log")):
            tail = f.read_text(encoding="utf-8", errors="replace").strip().splitlines()[-25:]
            log(f"\n--- {f.name} (last {len(tail)} lines) ---\n" + ("\n".join(tail) or "(empty)"))
    shutil.rmtree(tmp, ignore_errors=True)
    passed = sum(results)
    log(f"\n{passed}/{len(results)} checks passed")
    return 0 if passed == len(results) else 1


def _only_loopback(port: int) -> bool:
    """Nothing answers on this port from a non-loopback address of this machine."""
    try:
        addrs = {ai[4][0] for ai in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)}
    except OSError:
        return True
    for ip in addrs - {"127.0.0.1"}:
        with socket.socket() as s:
            s.settimeout(0.5)
            if s.connect_ex((ip, port)) == 0:
                return False
    return True


# ---------------------------------------------------------------------------
# Start / applications menu entry
# ---------------------------------------------------------------------------
# The bundle is unpacked, not installed by an installer, so the launcher adds its own menu entry on each normal
# start. It always points at the folder it was started from, so moving or replacing the folder keeps it working.
# Only the current user's menu is touched (no admin rights). --no-menu skips it; self-tests and --dev never do it.
def menu_entry_path() -> Path:
    if WINDOWS:
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
        return base / "Microsoft" / "Windows" / "Start Menu" / "Programs" / f"{APP_NAME}.lnk"
    base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / "applications" / "ai-arcade.desktop"


def desktop_entry(install: Path) -> str:
    """Linux applications-menu entry. Terminal=true: closing that window stops the games, as on Windows."""
    exe = str(install / "ai-arcade").replace("\\", "\\\\").replace('"', '\\"')
    return ("[Desktop Entry]\nType=Application\nName=AI Arcade\n"
            "Comment=Three AI games: Midnight Mansion, Fridge Wars, Quiz Showdown\n"
            f'Exec="{exe}"\nTerminal=true\nCategories=Game;\n')


def windows_start_file(install: Path) -> Path:
    """AI-Arcade.exe (has the arcade icon); AI-Arcade.cmd in a bundle built before the exe existed."""
    exe = install / "AI-Arcade.exe"
    return exe if exe.exists() else install / "AI-Arcade.cmd"


def add_menu_entry(install: Path) -> str | None:
    """Create or refresh the menu entry. Returns a problem in words, or None when it worked."""
    path = menu_entry_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if not WINDOWS:
            path.write_text(desktop_entry(install), encoding="utf-8")
            path.chmod(0o755)
            return None
        # Paths go in through the environment, never pasted into the PowerShell text.
        script = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:ARCADE_LNK);"
                  "$s.TargetPath=$env:ARCADE_TARGET;$s.WorkingDirectory=$env:ARCADE_DIR;"
                  "$s.Description='Three AI games';$s.Save()")
        env = {**os.environ, "ARCADE_LNK": str(path), "ARCADE_TARGET": str(windows_start_file(install)),
               "ARCADE_DIR": str(install)}
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                           env=env, capture_output=True, timeout=30, check=False)
        return None if r.returncode == 0 and path.exists() else "Windows did not create the shortcut."
    except (OSError, subprocess.SubprocessError) as exc:
        return f"{type(exc).__name__}"


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=f"Start {APP_NAME}.")
    p.add_argument("--dev", action="store_true", help="use the developer environments of a checkout")
    p.add_argument("--setup", action="store_true", help="open the setup page again (change key or email)")
    p.add_argument("--no-browser", action="store_true", help="do not open the browser")
    p.add_argument("--self-test", action="store_true", help="start with the practice model in a temporary folder, check, stop")
    p.add_argument("--no-menu", action="store_true", help="do not add AI Arcade to the Start / applications menu")
    args = p.parse_args(argv)
    layout = Layout(args.dev)
    missing = layout.missing()
    if missing:
        print("This copy of AI Arcade is incomplete. Missing:\n  " + "\n  ".join(missing))
        return 2
    if args.self_test:
        return self_test(layout)
    if not args.dev and not args.no_menu:
        problem = add_menu_entry(layout.install)
        where = "Start menu" if WINDOWS else "applications menu"
        print(f"Could not add {APP_NAME} to the {where} ({problem}); start it from this folder instead." if problem
              else f"{APP_NAME} is in your {where}.")

    data = data_dir()
    store = Store(data)
    if args.setup or not is_configured(store.load_config()):
        print(f"{APP_NAME}: first-run setup")
        if not run_setup(store, open_browser=not args.no_browser):
            return 1
    arcade = Arcade(layout, store, store.load_config(), store.load_secrets(), data)
    stopping = threading.Event()

    def on_signal(*_):
        stopping.set()

    for sig in [signal.SIGINT, signal.SIGTERM] + ([signal.SIGBREAK] if WINDOWS else []):
        signal.signal(sig, on_signal)
    try:
        print(f"Starting {APP_NAME}...")
        url = arcade.start()
        model = arcade.cfg.get("model", {})
        print(f"\n{APP_NAME} is running at {url}")
        print(f"Model: {'practice (free)' if model.get('provider') != 'real' else model.get('vendor', '') + ' ' + model.get('name', '')}. "
              f"Data: {data}\nClose this window or press Ctrl+C to stop.")
        if not args.no_browser:
            webbrowser.open(url)
        while not stopping.is_set():
            dead = [n for n, pr in arcade.procs.items() if pr.poll() is not None]
            if dead:
                print(f"{', '.join(dead)} stopped unexpectedly; see {data / 'logs'}. Shutting down.")
                break
            stopping.wait(1)
    except RuntimeError as exc:
        print(f"Could not start: {exc}")
        return 1
    finally:
        print("Stopping...")
        arcade.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
