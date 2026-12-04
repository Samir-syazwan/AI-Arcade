"""Keyword retrieval over the case documents (no embeddings needed).

Each ``## heading`` section of a file in ``data/case_files`` is one passage.
Passages are scored by how many distinct query words they share, with words
in the heading counting double.
"""
from __future__ import annotations

import re
from functools import lru_cache

from mystery.config import DATA, SEARCH_RESULTS

STOPWORDS = {
    "a", "an", "the", "and", "or", "of", "to", "in", "on", "at", "for", "with", "is", "was", "were",
    "be", "it", "this", "that", "what", "who", "when", "where", "why", "how", "did", "do", "does",
    "about", "any", "there", "from", "by", "as", "his", "her", "he", "she", "they", "i", "me", "my",
    "tell", "say", "says", "files", "file", "case", "notes", "please", "show",
}
WORD = re.compile(r"[a-z0-9]+")


def _words(text: str) -> set[str]:
    out = set()
    for w in WORD.findall(text.lower()):
        if w in STOPWORDS or len(w) < 2:
            continue
        out.add(w[:-1] if len(w) > 3 and w.endswith("s") else w)  # crude plural folding
    return out


@lru_cache(maxsize=1)
def passages() -> list[dict]:
    found: list[dict] = []
    for path in sorted((DATA / "case_files").glob("*.md")):
        heading, lines = None, []
        for line in path.read_text(encoding="utf-8").splitlines() + ["## "]:
            if line.startswith("## "):
                if heading and lines:
                    text = " ".join(l.strip() for l in lines if l.strip())
                    found.append({"source": path.name, "heading": heading, "text": text})
                heading, lines = line[3:].strip(), []
            elif not line.startswith("# "):
                lines.append(line)
    return found


def search(query: str, k: int = SEARCH_RESULTS) -> list[dict]:
    """Best matching passages, or an empty list when nothing is relevant."""
    q = _words(query)
    if not q:
        return []
    scored = []
    for p in passages():
        score = len(q & _words(p["text"])) + 2 * len(q & _words(p["heading"]))
        if score > 0:
            scored.append((score, p))
    scored.sort(key=lambda item: -item[0])
    return [{**p, "score": s} for s, p in scored[:k]]
