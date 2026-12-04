"""Start the three game services for a report run, and read what they recorded.

Each service runs in its own interpreter (mystery: this one; kitchen and quiz: their own .venv),
on a free local port, with:
  * a fresh random INTERNAL_SECRET for this run (never printed or saved);
  * its own SQLite files in the run's work folder (nothing touches the real databases);
  * RECORDER_FILE: shared/recorder.py appends one JSON line per model call, with the provider's
    own token counts. report.py reads only these lines.
Model settings come from the environment / .env as usual; the practice model is forced with
LLM_PROVIDER=fake.
"""
from __future__ import annotations

import json
import os
import secrets
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx

from shared.model_providers import ALIASES, PROVIDERS

VENDORS = {*PROVIDERS, *ALIASES}

ROOT = Path(__file__).resolve().parents[1]
SERVICES_DIR = ROOT / "services"
VENV_PY = "Scripts/python.exe" if os.name == "nt" else "bin/python"
INTERPRETERS = {
    "mystery": Path(os.environ.get("MYSTERY_PYTHON", sys.executable)),
    "kitchen": Path(os.environ.get("KITCHEN_PYTHON", SERVICES_DIR / "kitchen" / ".venv" / VENV_PY)),
    "quiz": Path(os.environ.get("QUIZ_PYTHON", SERVICES_DIR / "quiz" / ".venv" / VENV_PY)),
}


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Services:
    def __init__(self, games: list[str], work: Path, practice: bool):
        self.games = games
        self.work = work
        self.practice = practice
        self.secret = secrets.token_hex(32)
        self.urls: dict[str, str] = {}
        self.procs: dict[str, subprocess.Popen] = {}
        self.recorder_files = {g: work / f"calls_{g}.jsonl" for g in games}
        self._offsets = {g: 0 for g in games}

    def missing(self) -> list[str]:
        return [f"{g}: {INTERPRETERS[g]}" for g in self.games if not INTERPRETERS[g].exists()]

    def base_env(self) -> dict[str, str]:
        base = {k: v for k, v in os.environ.items() if k not in {"LOG_DIR", "TRACE_DIR", "RECORDER_FILE"}}
        base.update({
            "PYTHONPATH": os.pathsep.join([str(ROOT), str(SERVICES_DIR)]),
            "PYTHONIOENCODING": "utf-8",
            "INTERNAL_SECRET": self.secret,
            "MYSTERY_DB": str(self.work / "mystery.db"),
            "KITCHEN_DB": str(self.work / "kitchen.db"),
        })
        # The run's choice wins over .env, so --model fake can never make paid calls and --model real
        # always means the model, key and base URL configured in .env.
        # A real run keeps the vendor named in .env (anthropic, gemini, ...); "real" lets it be worked out.
        configured = os.environ.get("LLM_PROVIDER", "").strip().lower() or "real"
        base.update({"LLM_PROVIDER": "fake", "FAKE_MODE": "ok"} if self.practice
                    else {"LLM_PROVIDER": configured if configured in VENDORS else "real"})
        return base

    def start(self, wait_seconds: float = 120) -> None:
        self.work.mkdir(parents=True, exist_ok=True)
        base = self.base_env()
        for game in self.games:
            port = _free_port()
            env = {**base, "RECORDER_FILE": str(self.recorder_files[game])}
            log = open(self.work / f"{game}.log", "wb")
            self.procs[game] = subprocess.Popen(
                [str(INTERPRETERS[game]), "-m", "uvicorn", f"{game}.main:app", "--host", "127.0.0.1", "--port", str(port)],
                cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
            self.urls[game] = f"http://127.0.0.1:{port}"
        for game in self.games:
            self._wait(game, wait_seconds)

    def _wait(self, game: str, seconds: float) -> None:
        end = time.time() + seconds
        proc = self.procs[game]
        while time.time() < end:
            if proc.poll() is not None:
                raise RuntimeError(f"{game} service exited (code {proc.returncode}); see {self.work / (game + '.log')}")
            try:
                if httpx.get(f"{self.urls[game]}/health", timeout=2).status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            time.sleep(0.5)
        raise RuntimeError(f"{game} service did not start within {seconds:.0f}s; see {self.work / (game + '.log')}")

    def new_records(self, game: str) -> list[dict]:
        """Calls recorded by one service since the last read."""
        path = self.recorder_files[game]
        if not path.exists():
            return []
        with open(path, "rb") as fh:
            fh.seek(self._offsets[game])
            data = fh.read()
        complete = data[: data.rfind(b"\n") + 1]  # a line still being written waits for the next read
        self._offsets[game] += len(complete)
        return [json.loads(line) for line in complete.decode("utf-8").splitlines() if line.strip()]

    def stop(self) -> None:
        for proc in self.procs.values():
            if proc.poll() is None:
                if os.name == "nt":
                    # A venv's python.exe is a launcher that starts the real interpreter as a child; terminate()
                    # would stop only the launcher and leave the child holding its database open. Stop the tree.
                    subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True, check=False)
                else:
                    proc.terminate()
        for proc in self.procs.values():
            try:
                proc.wait(10)
            except subprocess.TimeoutExpired:
                proc.kill()
