"""Shared settings for every service.

Code owns which model is selected and whether required settings exist.
Secrets (model key, signing secret, database address) live only in ``.env``.
"""
from __future__ import annotations

import hmac
import os
from pathlib import Path

from dotenv import load_dotenv

from shared import model_providers

REPO_ROOT = Path(__file__).resolve().parent.parent

# Load .env once. Real environment variables win over the file (Docker, CI).
load_dotenv(REPO_ROOT / ".env", override=False)

PROVIDERS = model_providers.CHOICES  # kept for older imports


class MissingSetting(RuntimeError):
    """A required setting is not configured."""


def setting(name: str, default: str | None = None) -> str:
    """Return a configured value, or ``default``.

    A setting with no value and no default is required: stop with an error
    that names it. An empty string counts as "not set".
    """
    value = os.environ.get(name, "").strip()
    if value:
        return value
    if default is None:
        raise MissingSetting(f"Missing required setting {name}. Add it to .env (see .env.example).")
    return default


def flag(name: str, default: bool = False) -> bool:
    """Read a true/false setting."""
    return setting(name, "true" if default else "false").lower() in {"1", "true", "yes", "on"}


def number(name: str, default: float) -> float:
    raw = setting(name, str(default))
    try:
        return float(raw)
    except ValueError as exc:
        raise MissingSetting(f"Setting {name} must be a number, got {raw!r}.") from exc


def llm_settings() -> dict[str, str]:
    """The same four model settings for every framework, for any vendor (see shared.model_providers)."""
    provider = setting("LLM_PROVIDER", "fake").lower()
    if provider not in model_providers.CHOICES:
        raise MissingSetting(f"LLM_PROVIDER must be one of {sorted(model_providers.CHOICES)}, got {provider!r}.")
    if provider == "fake":
        return {"LLM_PROVIDER": "fake", "LLM_MODEL": "fake-model", "LLM_API_KEY": "", "LLM_BASE_URL": ""}
    return real_model_settings(provider)


def real_model_settings(provider: str = "real") -> dict[str, str]:
    """Resolve the configured real model, whatever LLM_PROVIDER says (the eval judge uses this)."""
    # OPENAI_* names are accepted as a fallback for an OpenAI account.
    model = setting("LLM_MODEL", "") or setting("OPENAI_MODEL", "")
    key = setting("LLM_API_KEY", "") or setting("OPENAI_API_KEY", "")
    base_url = setting("LLM_BASE_URL", "")
    if not model:
        setting("LLM_MODEL")  # raises, naming the setting
    try:
        resolved = model_providers.resolve(provider, model, base_url, key)
    except model_providers.ProviderError as exc:
        raise MissingSetting(str(exc)) from exc
    if not resolved["LLM_API_KEY"]:
        setting("LLM_API_KEY")
    return resolved


def is_fake() -> bool:
    """True when the practice model is selected."""
    return llm_settings()["LLM_PROVIDER"] == "fake"


def internal_secret() -> str:
    secret = setting("INTERNAL_SECRET")
    if len(secret) < 32:
        raise MissingSetting("INTERNAL_SECRET must be at least 32 characters.")
    return secret


def secrets_match(given: str | None, expected: str) -> bool:
    """Constant-time comparison so timing does not reveal the secret."""
    if not given:
        return False
    return hmac.compare_digest(given.encode(), expected.encode())


# ---------------------------------------------------------------------------
# Game services trust only the gateway (Stage 7).
# ---------------------------------------------------------------------------
try:  # FastAPI is installed in every service, but not needed for plain scripts.
    from fastapi import HTTPException, Request

    def from_gateway(request: Request) -> str:
        """FastAPI dependency for every game route.

        Requires the internal secret (constant-time check) and a player ID.
        Returns the player's ID as passed on by the gateway.
        """
        if not secrets_match(request.headers.get("x-internal-secret"), internal_secret()):
            raise HTTPException(status_code=403, detail="Calls must come through the gateway.")
        player_id = request.headers.get("x-player-id", "").strip()
        if not player_id:
            raise HTTPException(status_code=403, detail="Calls must come through the gateway.")
        return player_id

except ImportError:  # pragma: no cover
    pass
