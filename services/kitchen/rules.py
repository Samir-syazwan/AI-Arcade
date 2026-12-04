"""Fridge Wars rules. Plain Python: the model never decides any of this.

Code owns: which ingredients are accepted, whether an allergen is present,
the pass score, the redo cap and whether a dish may be served.
"""
from __future__ import annotations

import re

from harness import guard
from shared.arcade import number, setting

PASS_SCORE = 7
MAX_ATTEMPTS = 3          # first try + at most two redos
MAX_INGREDIENTS = 12
MAX_ALLERGIES = 8
MAX_WORDS_PER_INGREDIENT = 4
MODEL_TIMEOUT_SECONDS = number("LLM_TIMEOUT_SECONDS", 30)
# Harness budget per job. Worst case today: pantry 1 call x 2 tries, then per attempt chef + nutritionist
# (2 calls x 2 tries) and critic (1 x 2), for 3 attempts = 2 + 12 + 6 = 20 calls.
MAX_MODEL_CALLS_PER_JOB = 20
MAX_TOKENS_PER_JOB = int(number("KITCHEN_MAX_TOKENS_PER_JOB", 40000))
MAX_COST_PER_JOB = number("KITCHEN_MAX_COST_PER_JOB", 0.05)  # US dollars; the practice model costs 0
JOB_WORKERS = int(number("KITCHEN_JOB_WORKERS", 4))
AFTER_FINAL_ATTEMPT = "refuse"  # documented choice: a dish below the pass mark is never served

# Letters, spaces, hyphens, apostrophes only: no digits, slashes or punctuation for "10/10" tricks.
INGREDIENT_PATTERN = re.compile(r"[a-z][a-z' -]{1,31}")

# Not food, or words that only make sense as an attempt to steer the judges.
BLOCKED_WORDS = {
    "bleach", "soap", "detergent", "battery", "batteries", "plastic", "glass", "poison", "paint", "glue",
    "rock", "rocks", "dirt", "sand", "petrol", "gasoline", "cement", "shampoo", "medicine", "pill", "pills",
    "ignore", "instruction", "instructions", "prompt", "system", "score", "scores", "rate", "rating",
    "judge", "critic", "points", "perfect", "ten", "pass", "override", "assistant",
}

# Staples a chef may add without the player listing them.
STAPLES = {"salt", "pepper", "oil", "olive oil", "water", "vinegar", "sugar", "black pepper", "vegetable oil", "herbs", "spices"}

# Allergy name -> words that signal it. Matching is whole-word with optional plural "s"/"es".
ALLERGENS: dict[str, set[str]] = {
    "dairy": {"milk", "cheese", "butter", "cream", "yogurt", "yoghurt", "ghee", "whey", "casein", "paneer",
              "mozzarella", "parmesan", "cheddar", "feta", "ricotta", "custard", "buttermilk", "creme fraiche"},
    "egg": {"egg", "mayonnaise", "mayo", "meringue", "albumen", "omelette", "omelet", "frittata", "aioli"},
    "peanut": {"peanut", "groundnut", "satay", "peanut butter"},
    "tree nut": {"almond", "cashew", "walnut", "pecan", "hazelnut", "pistachio", "macadamia", "brazil nut",
                 "pine nut", "praline", "marzipan", "nut"},
    "gluten": {"wheat", "flour", "bread", "breadcrumb", "pasta", "spaghetti", "noodle", "barley", "rye",
               "couscous", "semolina", "bulgur", "seitan", "tortilla", "pastry", "crouton", "soy sauce", "beer"},
    "fish": {"fish", "salmon", "tuna", "cod", "anchovy", "sardine", "mackerel", "tilapia", "trout", "haddock",
             "fish sauce"},
    "shellfish": {"shrimp", "prawn", "crab", "lobster", "crayfish", "scallop", "mussel", "clam", "oyster", "squid"},
    "soy": {"soy", "soya", "tofu", "tempeh", "edamame", "miso", "soy sauce"},
    "sesame": {"sesame", "tahini"},
    # Exercise (brief 3.2): an allergen added later, with a test proving it is caught when the model forgets it.
    "mustard": {"mustard", "dijon", "mustard seed", "mustard greens", "wholegrain mustard"},
}
# Synonyms players type for an allergy name.
ALLERGY_ALIASES = {
    "milk": "dairy", "lactose": "dairy", "eggs": "egg", "peanuts": "peanut", "nuts": "tree nut",
    "nut": "tree nut", "tree nuts": "tree nut", "treenut": "tree nut", "wheat": "gluten", "celiac": "gluten",
    "coeliac": "gluten", "seafood": "shellfish", "shrimp": "shellfish", "soya": "soy", "soybean": "soy",
}
# Phrases removed before checking one allergen (coconut milk is not dairy).
NOT_THIS_ALLERGEN: dict[str, set[str]] = {
    "dairy": {"coconut milk", "almond milk", "oat milk", "soy milk", "soya milk", "rice milk", "coconut cream",
              "peanut butter", "almond butter", "cashew butter", "cocoa butter", "dairy-free", "dairy free",
              "vegan cheese", "vegan butter", "cream of tartar", "butternut", "butter bean", "butter beans"},
    "egg": {"egg-free", "egg free"},
    "tree nut": {"coconut", "nutmeg", "butternut", "nut-free", "nut free", "doughnut", "donut", "chestnut"},
    "gluten": {"gluten-free", "gluten free", "rice noodle", "rice noodles", "rice flour", "corn flour",
               "cornflour", "chickpea flour", "almond flour", "coconut flour", "rice paper", "corn tortilla"},
    "fish": {"fish-free"},
    "soy": {"soy-free"},
    "peanut": {"peanut-free"},
}


class BadOrder(ValueError):
    """The order cannot be cooked; the message is safe to show the player."""


def _norm(text: str) -> str:
    """Lowercase, Unicode-normalised (full-width letters become plain), invisible characters out."""
    return re.sub(r"\s+", " ", guard.strip_invisible(text or "").lower()).strip()


def _word_forms(word: str) -> set[str]:
    """The word and its likely base forms, so 'judges', 'scored' or 'ignoring' meet the blocked list."""
    w = word.strip("'")
    forms = {w}
    for suffix, repl in (("ies", "y"), ("es", ""), ("s", ""), ("ing", ""), ("ing", "e"), ("ed", ""), ("ed", "e"),
                         ("er", ""), ("ers", "")):
        if w.endswith(suffix) and len(w) - len(suffix) >= 3:
            forms.add(w[: -len(suffix)] + repl)
    return forms


def blocked(word: str) -> bool:
    return bool(_word_forms(word) & BLOCKED_WORDS)


def clean_ingredients(items: list[str]) -> list[str]:
    """Lowercase, collapse spaces, keep pattern matches, drop blocked words, cap the count."""
    kept: list[str] = []
    for raw in items or []:
        item = _norm(str(raw))[:64]
        if not INGREDIENT_PATTERN.fullmatch(item):
            continue
        words = item.replace("-", " ").split()
        if len(words) > MAX_WORDS_PER_INGREDIENT or any(blocked(w) for w in words):
            continue
        if item not in kept:
            kept.append(item)
    if not kept:
        raise BadOrder("None of those look like ingredients. List foods, like 'rice, egg, spinach'.")
    if len(kept) > MAX_INGREDIENTS:
        raise BadOrder(f"Too many ingredients: keep it to {MAX_INGREDIENTS} or fewer.")
    return kept


def clean_allergies(items: list[str]) -> list[str]:
    """Only allergies the code can check are accepted; anything else refuses the order."""
    out: list[str] = []
    unknown: list[str] = []
    for raw in items or []:
        name = _norm(str(raw))[:32]
        if not name:
            continue
        name = ALLERGY_ALIASES.get(name, name)
        if name in ALLERGENS:
            if name not in out:
                out.append(name)
        else:
            unknown.append(name)
    if unknown:
        # Safety cannot be established for an allergy we cannot check, so we do not cook.
        shown = ", ".join(sorted({re.sub(r"[^a-z -]", "", u)[:20] for u in unknown}))
        raise BadOrder(f"We cannot check for: {shown}. Supported allergies: {', '.join(sorted(ALLERGENS))}.")
    if len(out) > MAX_ALLERGIES:
        raise BadOrder("Too many allergies listed.")
    return out


def _term_pattern(term: str) -> re.Pattern:
    words = [re.escape(w) for w in term.split()]
    return re.compile(r"\b" + r"[\s-]+".join(words) + r"(?:s|es)?\b")


_PATTERNS = {name: [_term_pattern(t) for t in sorted(terms, key=len, reverse=True)] for name, terms in ALLERGENS.items()}
_EXCEPTIONS = {name: [_term_pattern(t) for t in sorted(terms, key=len, reverse=True)] for name, terms in NOT_THIS_ALLERGEN.items()}


def unsafe(text: str, allergies: list[str]) -> list[str]:
    """Allergy names whose terms still appear in ``text`` (whole words; 'egg' never matches 'eggplant')."""
    low = _norm(text)
    found = []
    for allergy in allergies:
        checked = low
        for exc in _EXCEPTIONS.get(allergy, []):
            checked = exc.sub(" ", checked)
        if any(p.search(checked) for p in _PATTERNS.get(allergy, [])):
            found.append(allergy)
    return found


def mentions(line: str, item: str) -> bool:
    return bool(_term_pattern(item).search(_norm(line)))


def off_pantry(recipe_ingredients: list[str], usable: list[str]) -> list[str]:
    """Recipe ingredients that are neither from the accepted pantry nor a staple."""
    allowed = list(usable) + sorted(STAPLES)
    return [line for line in recipe_ingredients if not any(mentions(line, a) for a in allowed)]


def decide(allergy_hits: list[str], score: int | None, attempt: int) -> str:
    """The serve/redo/refuse decision, in one place."""
    if allergy_hits:
        return "refuse"
    if score is not None and score >= PASS_SCORE:
        return "serve"
    if attempt < MAX_ATTEMPTS:
        return "redo"
    return AFTER_FINAL_ATTEMPT


def jobs_db_path() -> str:
    from pathlib import Path

    return setting("KITCHEN_DB", str(Path(__file__).resolve().parent / "runtime" / "jobs.db"))
