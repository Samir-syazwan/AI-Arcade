"""Background cooking jobs.

* A game is created empty (``new``); ``cook`` validates the order in code and
  queues one job. A player may have only one queued/running job at a time.
* Jobs run on a small thread pool and report progress the page can poll.
* Any model failure, timeout or wrong shape marks the job ``failed``: nothing
  is served and no result is recorded.
* Jobs are stored in SQLite so a finished result survives a restart. Jobs that
  were queued or running when the service stopped are marked failed on start.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from harness import guard
from kitchen import rules
from kitchen.crew import BadShape
from kitchen.flow import PROGRESS, CookingFlow
from shared.fake_model import ModelError
from shared.logs import log_event

ACTIVE = {"queued", "running"}
GAME_ID_LEN = 32
ALLERGY_NOTICE = ("Allergy checks are automatic and based on ingredient names. They are not a guarantee "
                  "that a dish is allergen-free: always check real ingredients yourself.")


class JobError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


class Jobs:
    def __init__(self, db_path: str | None = None, workers: int = rules.JOB_WORKERS):
        path = db_path or rules.jobs_db_path()
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.lock = threading.RLock()
        with self.lock:
            self.conn.execute("CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, owner TEXT NOT NULL, "
                              "status TEXT NOT NULL, data TEXT NOT NULL, updated REAL NOT NULL)")
            self.conn.execute("CREATE INDEX IF NOT EXISTS jobs_owner ON jobs(owner, status)")
            for (jid, data) in self.conn.execute("SELECT id, data FROM jobs WHERE status IN ('queued','running')").fetchall():
                d = json.loads(data)
                d.update(status="failed", stage="failed", error="The kitchen restarted while cooking. Nothing was served.")
                self._write(jid, d)
            self.conn.commit()
        self.pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="kitchen")

    def close(self) -> None:
        self.pool.shutdown(wait=True, cancel_futures=False)
        self.conn.close()

    # ---- storage ----
    def _write(self, job_id: str, data: dict) -> None:
        with self.lock:
            self.conn.execute(
                "INSERT INTO jobs (id, owner, status, data, updated) VALUES (?,?,?,?,?) "
                "ON CONFLICT(id) DO UPDATE SET status=excluded.status, data=excluded.data, updated=excluded.updated",
                (job_id, data["owner"], data["status"], json.dumps(data), time.time()))
            self.conn.commit()

    def _read(self, job_id: str) -> dict | None:
        with self.lock:
            row = self.conn.execute("SELECT data FROM jobs WHERE id=?", (job_id,)).fetchone()
        return json.loads(row[0]) if row else None

    def _update(self, job_id: str, **changes) -> dict:
        with self.lock:
            data = self._read(job_id)
            data.update(changes)
            self._write(job_id, data)
            return data

    def _owned(self, job_id: str, player_id: str) -> dict:
        data = self._read(job_id) if len(job_id or "") == GAME_ID_LEN and job_id.isalnum() else None
        if data is None or data["owner"] != player_id:
            raise JobError(404, "not_found", "No such game.")  # another player's game looks missing
        return data

    # ---- public API ----
    def create(self, player_id: str, request_id: str | None = None) -> dict:
        job_id = uuid.uuid4().hex
        data = {"id": job_id, "owner": player_id, "status": "new", "stage": "waiting for ingredients",
                "ingredients": [], "allergies": [], "usable": [], "rejected": [], "set_aside": [],
                "attempt": 0, "attempts": [], "outcome": "", "reason": "", "error": "", "events": []}
        self._write(job_id, data)
        guard.trace_for("kitchen", job_id, player_id).add("game_created", player=player_id)
        log_event("INFO", "game_created", request_id, game="kitchen", game_id=job_id, player=player_id)
        return self.view(data)

    def get(self, job_id: str, player_id: str) -> dict:
        return self.view(self._owned(job_id, player_id))

    def cook(self, job_id: str, player_id: str, ingredients: list[str], allergies: list[str],
             request_id: str | None = None) -> dict:
        try:
            clean_items = rules.clean_ingredients(ingredients)
            clean_allergies = rules.clean_allergies(allergies)
        except rules.BadOrder as exc:
            guard.trace_for("kitchen", job_id).add("refused", code="bad_order", items=len(ingredients or []),
                                                    allergies=len(allergies or []))
            log_event("INFO", "request_rejected", request_id, game="kitchen", game_id=job_id, reason="bad_order")
            raise JobError(422, "bad_order", str(exc)) from exc
        with self.lock:
            data = self._owned(job_id, player_id)
            if data["status"] != "new":
                guard.trace_for("kitchen", job_id).add("refused", code="already_cooked")
                raise JobError(409, "already_cooked", "This game has already been cooked. Start a new one.")
            busy = self.conn.execute("SELECT 1 FROM jobs WHERE owner=? AND status IN ('queued','running')",
                                     (player_id,)).fetchone()
            if busy:
                guard.trace_for("kitchen", job_id).add("refused", code="job_running")
                raise JobError(409, "job_running", "You already have a dish cooking. Wait for it to finish.")
            data = self._update(job_id, status="queued", stage="queued", ingredients=clean_items, allergies=clean_allergies)
        signals = sorted({s for i in ingredients or [] for s in guard.injection_signals(str(i))})
        guard.trace_for("kitchen", job_id).add("job_queued", accepted=len(clean_items),
                                                dropped=len(ingredients or []) - len(clean_items),
                                                allergies=clean_allergies, signals=signals)
        self.pool.submit(self._run, job_id, request_id)
        log_event("INFO", "job_queued", request_id, game="kitchen", game_id=job_id, player=player_id)
        return self.view(data)

    # ---- the worker ----
    def _run(self, job_id: str, request_id: str | None) -> None:
        data = self._update(job_id, status="running", stage="starting")

        def progress(stage: str, extra: dict) -> None:
            with self.lock:
                d = self._read(job_id)
                d["events"] = (d["events"] + [{"stage": stage, **extra, "at": round(time.time(), 3)}])[-30:]
                d.update(stage=stage, attempt=extra.get("attempt", d["attempt"]))
                # Steps already finished show as they happen (pantry report, judged attempts), so the
                # page can present each crew member's real output; nothing unfinished is written.
                st = flow.state
                d.update(usable=list(st.usable), rejected=list(st.rejected), set_aside=list(st.set_aside),
                         attempts=[dict(a) for a in st.attempts])
                self._write(job_id, d)

        PROGRESS[job_id] = progress
        flow = CookingFlow()
        # Harness scope: every model call in this job is counted and capped, and traced under the job.
        budget = guard.Budget(max_calls=rules.MAX_MODEL_CALLS_PER_JOB, max_tokens=rules.MAX_TOKENS_PER_JOB,
                              max_cost=rules.MAX_COST_PER_JOB)
        trace = guard.trace_for("kitchen", job_id, data["owner"])
        try:
            with guard.scope("kitchen", job_id, budget, data["owner"]):
                flow.kickoff(inputs={"job_id": job_id, "owner": data["owner"], "request_id": request_id,
                                     "ingredients": data["ingredients"], "allergies": data["allergies"]})
            s = flow.state
            if s.outcome not in {"served", "refused"}:
                raise RuntimeError("flow ended without a decision")
            trace.add("job_finished", outcome=s.outcome, attempts=s.attempt, calls=budget.calls, tokens=budget.tokens)
            self._update(job_id, status=s.outcome, stage=s.outcome, outcome=s.outcome, reason=s.reason,
                         usable=s.usable, rejected=s.rejected, set_aside=s.set_aside, attempt=s.attempt,
                         attempts=s.attempts)
            last = s.attempts[-1] if s.attempts else {}
            log_event("INFO", "dish_" + s.outcome, request_id, game="kitchen", game_id=job_id, player=data["owner"],
                      attempts=s.attempt, score=(last.get("verdict") or {}).get("score"),
                      allergy_hits=",".join(last.get("allergy_hits", [])) or None)
        except (ModelError, TimeoutError, BadShape) as exc:
            # Never serve a dish after a failed model step (budget spent counts as a failed step).
            trace.add("job_failed", error=type(exc).__name__, served=False, calls=budget.calls)
            self._fail(job_id, flow, request_id, type(exc).__name__,
                       "The kitchen's AI did not answer properly, so nothing was served. Please try a new game.")
        except Exception as exc:
            trace.add("job_failed", error=type(exc).__name__, served=False, calls=budget.calls)
            self._fail(job_id, flow, request_id, type(exc).__name__, "Something went wrong in the kitchen. Nothing was served.")
        finally:
            PROGRESS.pop(job_id, None)

    def _fail(self, job_id: str, flow: CookingFlow, request_id: str | None, error: str, message: str) -> None:
        s = flow.state
        self._update(job_id, status="failed", stage="failed", error=message, usable=s.usable,
                     rejected=s.rejected, set_aside=s.set_aside, attempt=s.attempt, attempts=s.attempts)
        log_event("WARNING", "job_failed", request_id, game="kitchen", game_id=job_id, outcome="failed", error=error)

    # ---- what the page sees ----
    @staticmethod
    def view(d: dict) -> dict:
        last = d["attempts"][-1] if d["attempts"] else None
        out = {
            "id": d["id"], "status": d["status"], "stage": d["stage"],
            "attempt": d["attempt"], "max_attempts": rules.MAX_ATTEMPTS, "pass_score": rules.PASS_SCORE,
            "ingredients": d["ingredients"], "allergies": d["allergies"],
            "pantry": {"usable": d["usable"], "rejected": d["rejected"], "set_aside": d["set_aside"]},
            "attempts": d["attempts"],
            "dish": None, "reason": d["reason"] or None, "error": d["error"] or None,
            "events": d["events"][-10:],
            "notice": ALLERGY_NOTICE,
        }
        if d["status"] == "served" and last:
            out["dish"] = {"recipe": last["recipe"], "nutrition": last["nutrition"], "verdict": last["verdict"]}
        if d["status"] in {"served", "refused"}:
            # Read by the gateway, which records it once per game_ref. Failed jobs record nothing.
            out["result"] = {
                "game_ref": f"kitchen:{d['id']}",
                "outcome": d["status"],
                "points": last["verdict"]["score"] if d["status"] == "served" else 0,
                "effort": max(0, d["attempt"] - 1),  # redos
            }
        return out
