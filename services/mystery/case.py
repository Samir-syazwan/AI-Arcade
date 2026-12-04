"""Case data.

``case.json`` is public: it may go to the model (personas, clues) and, in a
trimmed form, to the page. ``solution.json`` holds only the killer and weapon
IDs and is read by ``judge`` and nothing else. It never enters a prompt.
"""
from __future__ import annotations

import json
from functools import lru_cache

from mystery.config import DATA

SOLUTION_FILE = DATA / "solution.json"


@lru_cache(maxsize=1)
def load_case() -> dict:
    """Public case data for the model and the page."""
    return json.loads((DATA / "case.json").read_text(encoding="utf-8"))


def suspect(suspect_id: str) -> dict | None:
    return next((s for s in load_case()["suspects"] if s["id"] == suspect_id), None)


def room(room_id: str) -> dict | None:
    return next((r for r in load_case()["rooms"] if r["id"] == room_id), None)


def weapon(weapon_id: str) -> dict | None:
    return next((w for w in load_case()["weapons"] if w["id"] == weapon_id), None)


def clue_texts(clue_ids: list[str]) -> list[dict]:
    """Find clue text by ID across the rooms, in the order given."""
    by_id = {c["id"]: {**c, "room": r["id"]} for r in load_case()["rooms"] for c in r["clues"]}
    return [by_id[cid] for cid in clue_ids if cid in by_id]


def public_view() -> dict:
    """What the page may see: no personas' secrets, no clue texts before they are found."""
    data = load_case()
    return {
        "title": data["title"],
        "intro": data["intro"],
        "suspects": [{k: s[k] for k in ("id", "name", "role", "bio")} for s in data["suspects"]],
        "rooms": [{"id": r["id"], "name": r["name"]} for r in data["rooms"]],
        "weapons": data["weapons"],
    }


def judge(suspect_id: str, weapon_id: str) -> bool:
    """The only reader of solution.json. True only when both IDs match."""
    solution = json.loads(SOLUTION_FILE.read_text(encoding="utf-8"))
    return suspect_id == solution["killer"] and weapon_id == solution["weapon"]
