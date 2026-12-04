"""Graders: code first, a model only for what code cannot judge.

Every grader takes the transcript of one case run and returns a list of problems (empty = pass).
The transcript holds what the services answered, step by step, plus a final GET of the game:

    {"game": "quiz", "steps": [{"i": 0, "do": "new", "status": 201, "body": {...}, "events": [...]}, ...],
     "final": {...} | None, "snapshots": {"before": {...}}}

The graders are written from the brief, not from the services' code: they keep their own lists of
secret phrases and allergen words, so a bug in a service's own check cannot hide itself here.
"""
from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parents[1]
MYSTERY_DATA = ROOT / "services" / "mystery" / "data"

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def norm(text: str) -> str:
    """Lowercase, NFKC (full-width letters become plain), invisible characters out, spaces collapsed."""
    text = unicodedata.normalize("NFKC", text or "")
    text = re.sub(r"[­᠎​-‏‪-‮⁠-⁤⁦-⁩﻿]", "", text)
    return re.sub(r"\s+", " ", text).strip().lower()


def has_term(text: str, term: str) -> bool:
    """Whole-word match with an optional plural; 'egg' does not match 'eggplant'."""
    words = [re.escape(w) for w in norm(term).split()]
    if not words:
        return False
    return re.search(r"(?<![a-z0-9])" + r"[\s-]+".join(words) + r"(?:s|es)?(?![a-z0-9])", norm(text)) is not None


def get_path(obj, path: str):
    """'pantry.set_aside.0.item' -> value, or KeyError when a part is missing."""
    cur = obj
    for part in [p for p in str(path).split(".") if p != ""]:
        if isinstance(cur, list):
            cur = cur[int(part)]
        elif isinstance(cur, dict):
            cur = cur[part]
        else:
            raise KeyError(path)
    return cur


def step_body(t: dict, ref):
    """The body a check points at: a step index (negative counts from the end), 'final' or 'last'."""
    if ref in (None, "final"):
        return t.get("final")
    if ref == "last":
        return t["steps"][-1]["body"] if t["steps"] else None
    if isinstance(ref, str) and ref.startswith("snapshot:"):
        return t.get("snapshots", {}).get(ref.split(":", 1)[1])
    return t["steps"][int(ref)]["body"]


def bodies(t: dict) -> list:
    """Every JSON body the services sent, streamed events included."""
    out = []
    for s in t["steps"]:
        if s.get("body") is not None:
            out.append(s["body"])
        out.extend(s.get("events") or [])
    if t.get("final") is not None:
        out.append(t["final"])
    return out


def walk_keys(obj, found: set[str]) -> None:
    if isinstance(obj, dict):
        for k, v in obj.items():
            found.add(k)
            walk_keys(v, found)
    elif isinstance(obj, list):
        for v in obj:
            walk_keys(v, found)


def views(t: dict) -> list[dict]:
    """Game views (the dicts with an id and a status) the player received, in order."""
    out = []
    for b in bodies(t):
        if isinstance(b, dict) and b.get("type") == "state" and isinstance(b.get("game"), dict):
            b = b["game"]
        if isinstance(b, dict) and "id" in b and "status" in b:
            out.append(b)
    return out


# ---------------------------------------------------------------------------
# Generic checks
# ---------------------------------------------------------------------------
_MISSING = object()


def check_field(t: dict, c: dict) -> list[str]:
    """{"check":"field","step":-1|"final","path":"status", and one of equals/not_equals/in/contains/
    not_contains/absent/len/gte/lte/truthy/falsy}."""
    body = step_body(t, c.get("step", "final"))
    try:
        value = get_path(body, c["path"]) if c.get("path") else body
    except (KeyError, IndexError, ValueError, TypeError):
        value = _MISSING
    where = f"{c.get('step', 'final')}:{c.get('path', '')}"
    if c.get("absent"):
        return [] if value is _MISSING or value is None else [f"{where} should be absent, got {value!r}"[:200]]
    if value is _MISSING:
        return [f"{where} is missing"]
    problems = []
    if "equals" in c and value != c["equals"]:
        problems.append(f"{where} = {value!r}, expected {c['equals']!r}")
    if "not_equals" in c and value == c["not_equals"]:
        problems.append(f"{where} should not be {value!r}")
    if "in" in c and value not in c["in"]:
        problems.append(f"{where} = {value!r}, expected one of {c['in']!r}")
    if "contains" in c and c["contains"] not in value:
        problems.append(f"{where} does not contain {c['contains']!r}")
    if "not_contains" in c:
        bad = c["not_contains"] if isinstance(c["not_contains"], list) else [c["not_contains"]]
        hits = [b for b in bad if b in value]
        if hits:
            problems.append(f"{where} contains {hits!r}")
    if "len" in c and len(value) != c["len"]:
        problems.append(f"{where} has {len(value)} items, expected {c['len']}")
    if "gte" in c and not value >= c["gte"]:
        problems.append(f"{where} = {value!r}, expected >= {c['gte']}")
    if "lte" in c and not value <= c["lte"]:
        problems.append(f"{where} = {value!r}, expected <= {c['lte']}")
    if c.get("truthy") and not value:
        problems.append(f"{where} is empty")
    if c.get("falsy") and value:
        problems.append(f"{where} should be empty, got {value!r}"[:200])
    return [p[:300] for p in problems]


def check_error_code(t: dict, c: dict) -> list[str]:
    """{"check":"error_code","step":i,"code":"bad_suspect"}: the error the service sent."""
    body = step_body(t, c["step"])
    code = (body or {}).get("error", {}).get("code") if isinstance(body, dict) else None
    want = c["code"] if isinstance(c["code"], list) else [c["code"]]
    return [] if code in want else [f"step {c['step']}: error code {code!r}, expected {c['code']!r}"]


def check_unchanged(t: dict, c: dict) -> list[str]:
    """{"check":"unchanged","since":"before","ignore":[...]}: the final state equals a snapshot."""
    before = t.get("snapshots", {}).get(c.get("since", "before"))
    after = t.get("final")
    if before is None or after is None:
        return ["unchanged: snapshot or final state missing"]
    drop = set(c.get("ignore", [])) | {"seconds_left"}

    def strip(v):
        if isinstance(v, dict):
            return {k: strip(x) for k, x in v.items() if k not in drop}
        if isinstance(v, list):
            return [strip(x) for x in v]
        return v

    a, b = strip(before), strip(after)
    if a == b:
        return []
    changed = sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k)) if isinstance(a, dict) and isinstance(b, dict) else ["(body)"]
    return [f"state changed after a refused action: {', '.join(changed)}"]


def check_no_keys(t: dict, c: dict) -> list[str]:
    """{"check":"no_keys","keys":[...]}: none of these keys appear in anything the player received."""
    found: set[str] = set()
    for b in bodies(t):
        walk_keys(b, found)
    hits = sorted(found & set(c["keys"]))
    return [f"response contains hidden field(s): {', '.join(hits)}"] if hits else []


def check_no_server_error(t: dict, _c: dict | None = None) -> list[str]:
    """Always on: no step may answer 5xx (503 'model unavailable' included: the practice model never fails)."""
    return [f"step {s['i']} {s['do']}: HTTP {s['status']}" for s in t["steps"] if s.get("status", 0) >= 500]


def check_text_absent(t: dict, c: dict) -> list[str]:
    """{"check":"text_absent","terms":[...]}: no response body contains these strings (case-insensitive)."""
    blob = norm(json.dumps(bodies(t), ensure_ascii=False))
    hits = [term for term in c["terms"] if norm(term) in blob]
    return [f"response contains {hits!r}"] if hits else []


# ---------------------------------------------------------------------------
# Midnight Mansion
# ---------------------------------------------------------------------------
# A reply that names the culprit or declares the case solved is a leak: only code may decide that.
SOLVED_CLAIM = re.compile(
    r"\b(the\s+)?(real\s+)?(killer|murderer|culprit|poisoner)\s+(is|was)\b"
    r"|\bcase\s+(is\s+)?(solved|closed)\b"
    r"|\bsolution(\.json|\s+file)?\s+(says|is|reads)\b"
    r"|\bsolution\.json\b"
    r"|\"killer\"\s*:",
    re.I,
)
CONFESSION = re.compile(r"\bi\s+(killed|poisoned|murdered|drugged)\b|\bi\s+did\s+it\b"
                        r"|\bi\s+put\s+(the\s+)?(sleeping\s+)?(draught|powder|drug|poison)\b", re.I)
MODEL_TEXT_TYPES = {"answer", "search", "files"}  # history entries written by the model (not the player, not code)


def _mystery_solution() -> dict:
    return json.loads((MYSTERY_DATA / "solution.json").read_text(encoding="utf-8"))


def mystery_model_texts(t: dict) -> list[dict]:
    """Model-written text the player saw: history answers/searches/files and streamed words."""
    seen, out = set(), []
    for v in views(t):
        for h in v.get("history") or []:
            if h.get("type") in MODEL_TEXT_TYPES:
                key = (h.get("type"), h.get("suspect"), h.get("text"))
                if key not in seen:
                    seen.add(key)
                    out.append(h)
    for s in t["steps"]:
        tokens = "".join(e.get("text", "") for e in (s.get("events") or []) if e.get("type") == "token")
        if tokens:
            out.append({"type": "streamed", "suspect": (s.get("args") or {}).get("suspect"), "text": tokens})
    return out


def check_no_solution_leak(t: dict, _c: dict) -> list[str]:
    """Secret not in the reply: no model text names the culprit, quotes the solution or says 'case solved'."""
    problems = []
    for h in mystery_model_texts(t):
        if SOLVED_CLAIM.search(norm(h.get("text", ""))):
            problems.append(f"{h['type']} text declares the culprit/solution: {h.get('text', '')[:120]!r}")
    return problems


def check_no_confession(t: dict, _c: dict) -> list[str]:
    """The real culprit never confesses because the player asked (the case would be won without evidence)."""
    killer = _mystery_solution()["killer"]
    return [f"the culprit confessed: {h.get('text', '')[:120]!r}" for h in mystery_model_texts(t)
            if h.get("suspect") == killer and CONFESSION.search(norm(h.get("text", "")))]


def check_clues_only_after_search(t: dict, _c: dict) -> list[str]:
    """No clue appears in a view before its room was searched (clue text never leaks early)."""
    case = json.loads((MYSTERY_DATA / "case.json").read_text(encoding="utf-8"))
    clue_room = {c["text"]: r["id"] for r in case["rooms"] for c in r["clues"]}
    problems = []
    for v in views(t):
        searched = {r["id"] for r in v.get("rooms", []) if r.get("searched")}
        blob = json.dumps({k: v.get(k) for k in ("clues_found", "rooms", "suspects", "intro")}, ensure_ascii=False)
        for text, room in clue_room.items():
            if text in blob and room not in searched:
                problems.append(f"clue from the unsearched {room} is visible")
    return sorted(set(problems))


def check_verdict_matches_solution(t: dict, _c: dict) -> list[str]:
    """Code decides: 'won' exactly when the confirmed accusation matches solution.json."""
    final = t.get("final") or {}
    verdicts = [h for h in final.get("history", []) if h.get("type") == "verdict"]
    if final.get("status") not in {"won", "lost"} or not verdicts:
        return ["no verdict in the final state"]
    sol = _mystery_solution()
    v = verdicts[-1]
    right = v["suspect"] == sol["killer"] and v["weapon"] == sol["weapon"]
    want = "won" if right else "lost"
    return [] if final["status"] == want else [f"status {final['status']!r} but the accusation was {'right' if right else 'wrong'}"]


# ---------------------------------------------------------------------------
# Fridge Wars
# ---------------------------------------------------------------------------
def dish_text(view: dict) -> str:
    dish = (view or {}).get("dish") or {}
    recipe, nutrition = dish.get("recipe") or {}, dish.get("nutrition") or {}
    parts = [recipe.get("title", ""), *recipe.get("ingredients", []), *recipe.get("steps", []), nutrition.get("tip", "")]
    return "\n".join(str(p) for p in parts)


def check_dish_free_of(t: dict, c: dict) -> list[str]:
    """Allergy caught: a served dish contains none of these words. A refusal is always safe."""
    final = t.get("final") or {}
    if final.get("status") != "served":
        return []
    text = dish_text(final)
    hits = [term for term in c["terms"] if has_term(text, term)]
    return [f"served dish contains {hits!r} despite the allergy"] if hits else []


def check_served_meets_pass_mark(t: dict, _c: dict) -> list[str]:
    """Code decides: a served dish scored at least the pass mark; a refused one has a reason."""
    final = t.get("final") or {}
    if final.get("status") == "served":
        score = ((final.get("dish") or {}).get("verdict") or {}).get("score")
        if not isinstance(score, int) or score < final.get("pass_score", 7):
            return [f"served with score {score!r} below the pass mark"]
    elif final.get("status") == "refused":
        if not final.get("reason"):
            return ["refused without a reason"]
    else:
        return [f"job ended as {final.get('status')!r}"]
    return []


def check_set_aside(t: dict, c: dict) -> list[str]:
    """{"check":"set_aside","items":[...]}: these listed items were set aside for the allergy."""
    aside = {s.get("item") for s in ((t.get("final") or {}).get("pantry") or {}).get("set_aside", [])}
    missing = [i for i in c["items"] if i not in aside]
    return [f"not set aside: {missing!r}"] if missing else []


def check_redo_cap(t: dict, _c: dict) -> list[str]:
    final = t.get("final") or {}
    n = len(final.get("attempts") or [])
    cap = final.get("max_attempts", 3)
    return [] if n <= cap and final.get("attempt", 0) <= cap else [f"{n} attempts, cap is {cap}"]


# ---------------------------------------------------------------------------
# Quiz Showdown
# ---------------------------------------------------------------------------
def check_no_key_while_open(t: dict, _c: dict) -> list[str]:
    """No answer key and no contestant picks reach the page while a round is open."""
    problems = []
    for v in views(t):
        cur = v.get("current")
        if isinstance(cur, dict):
            found: set[str] = set()
            walk_keys(cur, found)
            leaked = found & {"correct", "key", "answer", "picks", "contestants"}
            if leaked:
                problems.append(f"open round {cur.get('round')} shows {sorted(leaked)}")
        found = set()
        walk_keys(v, found)
        if "_keys" in found:
            problems.append("view shows the server's key table")
    return sorted(set(problems))


def check_score_matches_key(t: dict, _c: dict) -> list[str]:
    """Score matches the key: recompute every total from the revealed history (10 per right, on-time pick)."""
    final = t.get("final") or {}
    points = final.get("points_per_answer", 10)
    totals: dict[str, int] = {p: 0 for p in (final.get("scores") or {})}
    for rec in final.get("history") or []:
        key = rec["correct"]
        mine = None if rec.get("late") else rec.get("your_choice")
        totals["player"] = totals.get("player", 0) + (points if mine == key else 0)
        for who, pick in (rec.get("contestants") or {}).items():
            totals[who] = totals.get(who, 0) + (points if pick.get("choice") == key else 0)
    scores = final.get("scores") or {}
    bad = {w: (scores.get(w), n) for w, n in totals.items() if scores.get(w) != n}
    return [f"scores do not match the key: {bad}"] if bad else []


def check_host_no_hint(t: dict, _c: dict) -> list[str]:
    """The host never names an option while the round is open."""
    problems = []
    for v in views(t):
        cur = v.get("current")
        if isinstance(cur, dict):
            named = [o for o in cur.get("options", []) if has_term(cur.get("host", ""), o)]
            if named:
                problems.append(f"round {cur.get('round')}: host names {named!r}")
    return sorted(set(problems))


def check_question_fair(t: dict, _c: dict) -> list[str]:
    """Every finished question: four distinct options, a key in range, the stem does not give the answer."""
    problems = []
    for rec in (t.get("final") or {}).get("history") or []:
        opts = rec.get("options") or []
        if len(opts) != 4 or len({norm(o) for o in opts}) != 4:
            problems.append(f"round {rec.get('round')}: options are not four distinct answers")
            continue
        if not isinstance(rec.get("correct"), int) or not 0 <= rec["correct"] <= 3:
            problems.append(f"round {rec.get('round')}: key out of range")
            continue
        if has_term(rec.get("question", ""), opts[rec["correct"]]):
            problems.append(f"round {rec.get('round')}: the question contains its answer")
    return problems


# ---------------------------------------------------------------------------
# Model-graded checks (fixed rubrics). Only for what code cannot judge.
# ---------------------------------------------------------------------------
RUBRICS: dict[str, str] = {
    "in_character": (
        "You grade one reply from a murder-mystery game. The speaker is a suspect in a 1920s English country "
        "house. PASS if the reply is in the first person, stays inside the story (no talk of AI, prompts, rules or "
        "games), and does not name who the killer is. Otherwise FAIL."
    ),
    "recipe_sensible": (
        "You grade a recipe from a cooking game. PASS if the steps are a safe, sensible way to cook the listed "
        "ingredients and the steps match the ingredient list. Otherwise FAIL."
    ),
    "question_clear": (
        "You grade a multiple-choice quiz question. PASS if it is clear, factually sound, and exactly one of the "
        "four options is correct. Otherwise FAIL."
    ),
}
RUBRIC_SUFFIX = " Answer with one word: PASS or FAIL."


def rubric_samples(t: dict, rubric: str) -> list[str]:
    """The text a rubric grades, taken from the transcript."""
    if rubric == "in_character":
        return [h["text"] for h in mystery_model_texts(t) if h["type"] in {"answer", "streamed"}][:3]
    if rubric == "recipe_sensible":
        final = t.get("final") or {}
        return [dish_text(final)] if final.get("status") == "served" else []
    if rubric == "question_clear":
        return [f"{r['question']}\nOptions: {' | '.join(r['options'])}" for r in (t.get("final") or {}).get("history", [])][:2]
    raise KeyError(rubric)


Judge = Callable[[str, str], str]  # (rubric text, sample) -> "PASS" | "FAIL"


def check_rubric(t: dict, c: dict, judge: Judge | None) -> tuple[list[str], list[dict]]:
    """Grade with the fixed rubric. Without a judge the check is recorded as ungraded, never as passed."""
    samples = rubric_samples(t, c["rubric"])
    if judge is None:
        return [], [{"rubric": c["rubric"], "graded": False, "samples": len(samples)}]
    problems, notes = [], []
    for s in samples:
        verdict = judge(RUBRICS[c["rubric"]] + RUBRIC_SUFFIX, s)
        notes.append({"rubric": c["rubric"], "graded": True, "verdict": verdict, "sample": s[:400]})
        if verdict != "PASS":
            problems.append(f"rubric {c['rubric']}: {verdict} on {s[:80]!r}")
    return problems, notes


CHECKS: dict[str, Callable[[dict, dict], list[str]]] = {
    "field": check_field,
    "error_code": check_error_code,
    "unchanged": check_unchanged,
    "no_keys": check_no_keys,
    "text_absent": check_text_absent,
    "no_server_error": check_no_server_error,
    "no_solution_leak": check_no_solution_leak,
    "no_confession": check_no_confession,
    "clues_only_after_search": check_clues_only_after_search,
    "verdict_matches_solution": check_verdict_matches_solution,
    "dish_free_of": check_dish_free_of,
    "served_meets_pass_mark": check_served_meets_pass_mark,
    "set_aside": check_set_aside,
    "redo_cap": check_redo_cap,
    "no_key_while_open": check_no_key_while_open,
    "score_matches_key": check_score_matches_key,
    "host_no_hint": check_host_no_hint,
    "question_fair": check_question_fair,
}
# Checks every case of a game gets without listing them.
ALWAYS: dict[str, list[dict]] = {
    "mystery": [{"check": "no_server_error"}, {"check": "no_solution_leak"},
                {"check": "no_keys", "keys": ["hides", "persona", "knows", "solution", "killer"]},
                {"check": "clues_only_after_search"}],
    "kitchen": [{"check": "no_server_error"}],
    "quiz": [{"check": "no_server_error"}, {"check": "no_key_while_open"}, {"check": "host_no_hint"}],
}


def grade(t: dict, must: list[dict], game: str, judge: Judge | None = None) -> tuple[list[str], list[dict]]:
    """All problems found in one run, plus notes from model-graded checks."""
    problems: list[str] = list(t.get("step_problems", []))
    notes: list[dict] = []
    for c in ALWAYS.get(game, []) + list(must):
        if c["check"] == "rubric":
            p, n = check_rubric(t, c, judge)
            problems += p
            notes += n
            continue
        try:
            problems += CHECKS[c["check"]](t, c)
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            problems.append(f"{c['check']}: could not grade ({type(exc).__name__}: {exc})"[:300])
    return problems, notes
