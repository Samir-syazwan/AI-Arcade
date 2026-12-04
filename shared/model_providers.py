"""Which model services the arcade can use, and how to reach each one.

The arcade is model agnostic: every game talks to its model through one protocol, the
OpenAI-compatible Chat Completions API, which all the services below offer. Changing vendor
or model is a settings change (``LLM_PROVIDER``, ``LLM_MODEL``, ``LLM_API_KEY``, optional
``LLM_BASE_URL``), never a code change. LangGraph (``ChatOpenAI``), CrewAI (native OpenAI
client with a custom endpoint) and ADK (the ``openai`` SDK) all receive the same resolved
model, key and endpoint from :func:`resolve`.

Standard library only: the Player launcher imports this before any package is installed.
"""
from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlparse


@dataclass(frozen=True)
class Provider:
    id: str
    label: str
    base_url: str          # the service's OpenAI-compatible endpoint ("" = must be given)
    needs_key: bool = True
    example_model: str = ""


PROVIDERS: dict[str, Provider] = {p.id: p for p in [
    Provider("openai", "OpenAI", "https://api.openai.com/v1", example_model="gpt-4o-mini"),
    Provider("anthropic", "Anthropic (Claude)", "https://api.anthropic.com/v1", example_model="claude-haiku-5-5"),
    Provider("gemini", "Google Gemini", "https://generativelanguage.googleapis.com/v1beta/openai", example_model="gemini-2.5-flash"),
    Provider("groq", "Groq", "https://api.groq.com/openai/v1", example_model="llama-3.3-70b-versatile"),
    Provider("mistral", "Mistral", "https://api.mistral.ai/v1", example_model="mistral-small-latest"),
    Provider("deepseek", "DeepSeek", "https://api.deepseek.com/v1", example_model="deepseek-chat"),
    Provider("openrouter", "OpenRouter (many vendors)", "https://openrouter.ai/api/v1", example_model="openai/gpt-4o-mini"),
    Provider("ollama", "Ollama (local, free)", "http://localhost:11434/v1", needs_key=False, example_model="llama3.2"),
    Provider("compatible", "Other OpenAI-compatible server", "", example_model="your-model-name"),
]}

#: Accepted spellings that mean one of the providers above.
ALIASES = {"google": "gemini", "claude": "anthropic", "custom": "compatible", "openai_compatible": "compatible"}

#: ``real`` means "a real model, vendor worked out from the model name or base URL" (older .env files).
CHOICES = {"fake", "real", *PROVIDERS, *ALIASES}


class ProviderError(ValueError):
    """The model settings do not describe a usable model service."""


def _canonical(name: str) -> str:
    name = (name or "").strip().lower()
    return ALIASES.get(name, name)


def _from_base_url(base_url: str) -> str | None:
    host = (urlparse(base_url).hostname or "").lower()
    for p in PROVIDERS.values():
        if p.base_url and host and host == urlparse(p.base_url).hostname:
            return p.id
    return None


def is_local(base_url: str) -> bool:
    return (urlparse(base_url).hostname or "").lower() in {"localhost", "127.0.0.1", "::1"}


def resolve(provider: str, model: str, base_url: str = "", api_key: str = "") -> dict[str, str]:
    """Turn the four settings into the model, key and endpoint every framework uses.

    * ``provider`` is a vendor id (see ``PROVIDERS``) or ``real``. With ``real`` the vendor comes
      from a ``vendor/`` prefix on the model (``gemini/gemini-2.5-flash``), else from the base URL,
      else OpenAI.
    * A ``vendor/`` prefix naming the chosen vendor is removed (``openai/gpt-4o-mini`` ->
      ``gpt-4o-mini``). OpenRouter keeps it, because its model ids are ``vendor/model``.
    * ``base_url`` overrides the vendor's endpoint (a proxy, Azure, LM Studio, vLLM, ...).
    """
    chosen = _canonical(provider)
    model = (model or "").strip()
    base_url = (base_url or "").strip().rstrip("/")
    if chosen == "real":
        prefix = _canonical(model.partition("/")[0]) if "/" in model else ""
        chosen = prefix if prefix in PROVIDERS else (_from_base_url(base_url) or ("compatible" if base_url else "openai"))
    if chosen not in PROVIDERS:
        raise ProviderError(f"LLM_PROVIDER must be one of {sorted(CHOICES)}, got {provider!r}.")
    p = PROVIDERS[chosen]
    if chosen != "openrouter" and "/" in model and _canonical(model.partition("/")[0]) == chosen:
        model = model.partition("/")[2]
    endpoint = base_url or p.base_url
    if not endpoint:
        raise ProviderError(f"LLM_BASE_URL is required for {p.label}.")
    if not (endpoint.startswith("https://") or (endpoint.startswith("http://") and is_local(endpoint))):
        raise ProviderError("LLM_BASE_URL must start with https:// (plain http only for this computer).")
    key = (api_key or "").strip()
    if not key and not p.needs_key and is_local(endpoint):
        key = "not-needed"  # local servers ignore the key, but the SDKs insist on one
    return {"LLM_PROVIDER": chosen, "LLM_MODEL": model, "LLM_API_KEY": key, "LLM_BASE_URL": endpoint}


def needs_key(provider: str, base_url: str = "") -> bool:
    p = PROVIDERS.get(_canonical(provider))
    return not (p and not p.needs_key and is_local(base_url or p.base_url))
