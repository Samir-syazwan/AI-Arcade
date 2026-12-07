"""Player build: settings and secrets, setup page, process settings, ports, bundle builder."""
from __future__ import annotations

import json
import os
import socket
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import build  # noqa: E402
import launcher as L  # noqa: E402


@pytest.fixture
def store(tmp_path):
    return L.Store(tmp_path / "data")


def test_secrets_round_trip_and_are_not_plain_on_windows(store):
    store.save_secrets({"llm_api_key": "sk-test-not-real", "jwt_secret": "j" * 48})
    assert store.load_secrets()["llm_api_key"] == "sk-test-not-real"
    raw = store.secrets_file.read_bytes()
    if L.WINDOWS:
        assert b"sk-test-not-real" not in raw  # DPAPI-encrypted
    else:
        assert (store.secrets_file.stat().st_mode & 0o077) == 0 and (store.folder.stat().st_mode & 0o077) == 0


def test_practice_setup_needs_no_key_and_turns_mail_off(store):
    ok, _ = L.apply_setup(store, {"provider": "fake"})
    cfg, sec = store.load_config(), store.load_secrets()
    assert ok and L.is_configured(cfg) and cfg["email"]["enabled"] is False
    assert len(sec["jwt_secret"]) >= 48 and sec["llm_api_key"] == ""


def test_real_model_needs_name_and_key(store):
    assert L.apply_setup(store, {"provider": "real", "model": "m"})[0] is False
    assert L.apply_setup(store, {"provider": "real", "api_key": "k"})[0] is False
    assert L.apply_setup(store, {"provider": "real", "model": "m", "api_key": "k"})[0] is True


def test_empty_secret_fields_keep_the_saved_values(store):
    L.apply_setup(store, {"provider": "real", "model": "m", "api_key": "first-key", "mail_host": "smtp.example.com",
                          "mail_username": "me@example.com", "mail_password": "app-pass"})
    jwt = store.load_secrets()["jwt_secret"]
    L.apply_setup(store, {"provider": "real", "model": "m2", "mail_host": "smtp.example.com", "mail_username": "me@example.com"})
    sec = store.load_secrets()
    assert sec["llm_api_key"] == "first-key" and sec["mail_password"] == "app-pass" and sec["jwt_secret"] == jwt
    assert store.load_config()["email"]["enabled"] is True


def test_half_filled_email_is_refused(store):
    ok, msg = L.apply_setup(store, {"provider": "fake", "mail_host": "smtp.example.com"})
    assert not ok and "email" in msg.lower()


def test_setup_page_escapes_saved_values():
    page = L.render_setup({"model": {"provider": "real", "name": '"><script>alert(1)</script>'}}, {})
    assert "<script>alert(1)" not in page and "&lt;script&gt;" in page


def test_setup_page_never_shows_saved_secrets(store):
    L.apply_setup(store, {"provider": "real", "model": "m", "api_key": "sk-hidden-123"})
    page = L.render_setup(store.load_config(), store.load_secrets())
    assert "sk-hidden-123" not in page and "saved; leave empty to keep it" in page


def test_key_test_without_network_cases():
    assert L.test_key("fake", "", "", "") == (True, "The practice model needs no key.")
    assert L.test_key("real", "m", "", "")[0] is False
    assert L.test_key("real", "m", "http://evil.example.com", "k")[1].startswith("The base URL must start with https")


def test_setup_server_requires_the_token(store, monkeypatch):
    urls = []
    monkeypatch.setattr(L, "print", lambda *a, **k: urls.append(" ".join(map(str, a))), raising=False)
    result = {}
    t = threading.Thread(target=lambda: result.setdefault("saved", L.run_setup(store, open_browser=False, timeout=20)))
    t.start()
    for _ in range(50):
        if urls:
            break
        time.sleep(0.1)
    url = urls[0].split("Setup page: ", 1)[1]
    base, token = url.split("/?t=")
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(base + "/?t=wrong", timeout=5)
    assert e.value.code == 403
    assert b"AI Arcade" in urllib.request.urlopen(url, timeout=5).read()

    def post(path, body, tok):
        req = urllib.request.Request(base + path, json.dumps(body).encode(), method="POST",
                                     headers={"content-type": "application/json", "x-setup-token": tok})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as err:
            return err.code, {}

    assert post("/save", {"provider": "fake"}, "wrong")[0] == 403
    status, out = post("/save", {"provider": "fake"}, token)
    assert status == 200 and out["ok"]
    t.join(10)
    assert result["saved"] is True and L.is_configured(store.load_config())


def test_process_settings(store, tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "host-secret")  # a key in the player's own environment
    L.apply_setup(store, {"provider": "fake"})
    arcade = L.Arcade(L.Layout(dev=True), store, store.load_config(), store.load_secrets(), tmp_path / "d")
    arcade.ports = {"mystery": 1, "kitchen": 2, "quiz": 3, "gateway": 4, "site": 5}
    arcade.site_url = "http://127.0.0.1:5"
    env = arcade.env_for()
    assert env["LLM_PROVIDER"] == "fake" and env["LLM_API_KEY"] == ""
    assert env["MAIL_BACKEND"] == "disabled" and env["RATE_LIMIT_BACKEND"] == "memory"
    assert env["DATABASE_URL"].startswith("sqlite:///") and env["ALLOWED_ORIGINS"] == "http://127.0.0.1:5"
    assert env["MYSTERY_URL"] == "http://127.0.0.1:1" and len(env["INTERNAL_SECRET"]) == 64
    assert "OPENAI_API_KEY" not in env and "host-secret" not in env.values()  # only listed variables pass
    assert not any(k.startswith("POSTGRES") or k == "REDIS_URL" for k in env)


def test_free_port_skips_a_port_answering_on_loopback():
    with socket.socket() as busy:
        busy.bind(("127.0.0.1", 0))
        busy.listen()
        port = busy.getsockname()[1]
        assert L.in_use(port)
        assert L.free_port(port) != port


def test_data_lives_outside_the_install_folder():
    assert L.HERE not in L.data_dir().parents and L.data_dir() != L.HERE


# ---------------------------------------------------------------------------
# Bundle builder (no downloads here)
# ---------------------------------------------------------------------------
def test_pick_python_assets_takes_the_newest_release_with_both_versions():
    triple = "x86_64-pc-windows-msvc"

    def asset(v):
        return {"name": f"cpython-{v}+20261101-{triple}-install_only.tar.gz", "browser_download_url": "u"}

    releases = [
        {"tag_name": "20261201", "assets": [asset("3.14.3"), {"name": "SHA256SUMS", "browser_download_url": "s"}]},
        {"tag_name": "20261101", "assets": [asset("3.14.1"), asset("3.14.2"), asset("3.13.9"),
                                            {"name": "SHA256SUMS", "browser_download_url": "s"}]},
    ]
    rel, found = build.pick_python_assets(releases, triple, {"3.14", "3.13"})
    assert rel["tag"] == "20261101" and found["3.14"]["version"] == "3.14.2" and found["3.13"]["version"] == "3.13.9"


def test_parse_sums():
    text = f"{'a' * 64}  node-v26.1.0-win-x64.zip\n{'b' * 64} *other.tar.gz\nnot a line\n"
    assert build.parse_sums(text) == {"node-v26.1.0-win-x64.zip": "a" * 64, "other.tar.gz": "b" * 64}


def test_run_requirements_drop_tests_and_merge_duplicates():
    reqs = build.run_requirements(build.REQUIREMENTS["core"])
    names = [r.split("=")[0].split("[")[0].lower() for r in reqs]
    assert "pytest" not in names and "fakeredis" not in names
    assert names.count("fastapi") == 1 and "langgraph" in names and "argon2-cffi" in names


def test_copy_excludes_dev_data(tmp_path):
    src = tmp_path / "src"
    (src / "tests").mkdir(parents=True)
    (src / "runtime").mkdir()
    (src / "tests" / "test_x.py").write_text("x")
    (src / "runtime" / "jobs.db").write_text("x")
    (src / ".env").write_text("SECRET=1")
    (src / "keep.py").write_text("x")
    (src / "data").mkdir()
    (src / "data" / "case.json").write_text("{}")
    n = build.copy_tree(src, tmp_path / "out")
    assert n == 2 and (tmp_path / "out" / "keep.py").exists() and (tmp_path / "out" / "data" / "case.json").exists()
    assert build.scan_for_dev_data(tmp_path / "out") == []
    (tmp_path / "out" / "arcade.db").write_text("x")
    assert build.scan_for_dev_data(tmp_path / "out") == ["arcade.db"]


def test_setup_offers_every_model_service_and_saves_the_choice(tmp_path):
    page = L.render_setup({}, {})
    for vendor in ("openai", "anthropic", "gemini", "ollama", "compatible"):
        assert f'value="{vendor}"' in page
    store = L.Store(tmp_path)
    ok, _ = L.apply_setup(store, {"provider": "real", "vendor": "ollama", "model": "llama3.2"})  # local: no key
    assert ok and store.load_config()["model"]["vendor"] == "ollama"
    assert L.apply_setup(store, {"provider": "real", "vendor": "anthropic", "model": "claude-haiku-5-5"})[0] is False
    assert L.test_key("real", "m", "", "", vendor="compatible")[0] is False


def test_menu_entry_points_at_the_install_folder(tmp_path, monkeypatch):
    """The bundle adds itself to the current user's Start / applications menu (brief section 10)."""
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    install = tmp_path / "AI Arcade folder"
    install.mkdir()
    assert L.add_menu_entry(install) is None
    entry = L.menu_entry_path()
    assert entry.exists() and tmp_path in entry.parents
    if L.WINDOWS:
        assert entry.name == "AI Arcade.lnk"
    else:
        text = entry.read_text()
        assert f'Exec="{install / "ai-arcade"}"' in text and "Terminal=true" in text


def test_windows_menu_entry_prefers_the_exe(tmp_path):
    assert L.windows_start_file(tmp_path).name == "AI-Arcade.cmd"   # older bundle without the exe
    (tmp_path / "AI-Arcade.exe").write_bytes(b"MZ")
    assert L.windows_start_file(tmp_path).name == "AI-Arcade.exe"


@pytest.mark.skipif(sys.platform != "win32", reason="AI-Arcade.exe is built on Windows only")
def test_exe_builds_and_explains_a_half_unpacked_folder(tmp_path):
    """AI-Arcade.exe compiles with the C# compiler Windows ships, and says what to do when files are missing."""
    import subprocess
    exe = build.build_exe(tmp_path)
    r = subprocess.run([str(exe), "--self-test"], capture_output=True, text=True, stdin=subprocess.DEVNULL,
                       timeout=30, check=False)
    assert r.returncode == 2 and "Extract All" in r.stderr


def test_self_test_and_dev_never_touch_the_menu():
    import inspect
    src = inspect.getsource(L.main)
    assert src.index("return self_test(layout)") < src.index("add_menu_entry")
    assert "not args.dev and not args.no_menu" in src


def test_developer_traces_and_logs_never_ship(tmp_path):
    """A local build once copied services/kitchen/traces (recorded prompts) into the bundle."""
    src = tmp_path / "src"
    for f in ["main.py", "traces/kitchen/run.jsonl", "logs/kitchen.jsonl", "data/case.json"]:
        (src / f).parent.mkdir(parents=True, exist_ok=True)
        (src / f).write_text("x")
    dest = tmp_path / "out" / "app" / "services" / "kitchen"
    build.copy_tree(src, dest)
    shipped = sorted(str(p.relative_to(dest)).replace("\\", "/") for p in dest.rglob("*") if p.is_file())
    assert shipped == ["data/case.json", "main.py"]
    (dest / "traces").mkdir()
    (dest / "traces" / "leak.jsonl").write_text("x")
    assert build.scan_for_dev_data(tmp_path / "out") == [str(Path("app/services/kitchen/traces/leak.jsonl"))]
