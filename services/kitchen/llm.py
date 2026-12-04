"""The LLM every Fridge Wars agent uses.

``KitchenLLM`` is a CrewAI ``BaseLLM``. Each model call goes through
``shared.logs.timed_model_call`` so it is logged and recorded once, with the
provider's own token counts (a before/after snapshot of the inner LLM).

* ``LLM_PROVIDER=fake``: replays ``shared.fake_model`` kitchen answers. The
  practice recipe may contain ``{pantry}`` placeholders, filled with the
  accepted ingredients so practice games use what the player typed.
* any real provider (``openai``, ``anthropic``, ``gemini``, ``ollama``, ... see
  ``shared/model_providers.py``): wraps ``crewai.LLM``'s OpenAI-compatible client
  on the resolved endpoint, with a timeout.
"""
from __future__ import annotations

import json
import os
from typing import Any

# No telemetry or tracing leaves this computer: the cloud is used only for model calls.
os.environ.setdefault("CREWAI_DISABLE_TELEMETRY", "true")
os.environ.setdefault("OTEL_SDK_DISABLED", "true")
os.environ.setdefault("CREWAI_TRACING_ENABLED", "false")
os.environ.setdefault("CREWAI_DISABLE_VERSION_CHECK", "true")

from crewai.llms.base_llm import BaseLLM  # noqa: E402
from pydantic import ConfigDict, Field, PrivateAttr  # noqa: E402

from kitchen import rules  # noqa: E402
from shared.arcade import is_fake, llm_settings  # noqa: E402
from shared.fake_model import FAKE_MODEL_NAME, ModelError, ModelTimeout, fake_reply  # noqa: E402
from shared.logs import timed_model_call  # noqa: E402
from shared.recorder import ModelResult  # noqa: E402

PROMPTS: list[dict] = []  # in-memory only (tests/evals); never logged
MAX_PROMPTS_KEPT = 500


def _messages_text(messages: Any) -> str:
    if isinstance(messages, str):
        return messages
    parts = []
    for m in messages or []:
        content = m.get("content", "") if isinstance(m, dict) else getattr(m, "content", "")
        parts.append(content if isinstance(content, str) else json.dumps(content, default=str))
    return "\n".join(parts)


def _fill_pantry(text: str, usable: list[str]) -> str:
    """Practice mode: put the accepted ingredients into the fixed recipe."""
    if "{pantry" not in text:
        return text
    data = json.loads(text)
    joined = ", ".join(usable) if usable else "leftovers"
    data["ingredients"] = [i for item in data.get("ingredients", []) for i in (usable if item == "{pantry}" else [item])]
    data["title"] = data.get("title", "").replace("{first}", (usable[0] if usable else "leftover").title())
    data["steps"] = [s.replace("{pantry_text}", joined) for s in data.get("steps", [])]
    return json.dumps(data)


class KitchenLLM(BaseLLM):
    model_config = ConfigDict(arbitrary_types_allowed=True)

    step: str = "kitchen"
    usable: list[str] = Field(default_factory=list)
    request_id: str | None = None
    player_id: str | None = None
    _inner: Any = PrivateAttr(default=None)

    def model_post_init(self, __context: Any) -> None:
        super().model_post_init(__context)
        if not is_fake():
            from crewai import LLM

            s = llm_settings()
            # custom_openai: always CrewAI's OpenAI-compatible client on the resolved endpoint, so the
            # vendor is chosen by settings alone (a "claude-..." or "gemini-..." name must not make
            # CrewAI look for a vendor SDK). See shared/model_providers.py.
            self._inner = LLM(model=s["LLM_MODEL"], api_key=s["LLM_API_KEY"], base_url=s["LLM_BASE_URL"],
                              timeout=rules.MODEL_TIMEOUT_SECONDS, custom_openai=True)

    # CrewAI asks these before deciding how to prompt.
    def supports_function_calling(self) -> bool:
        return False

    def supports_stop_words(self) -> bool:
        return False

    def get_context_window_size(self) -> int:
        return 32000

    def call(self, messages, tools=None, callbacks=None, available_functions=None,
             from_task=None, from_agent=None, response_model=None):
        prompt = _messages_text(messages)
        PROMPTS.append({"step": self.step, "text": prompt})
        del PROMPTS[:-MAX_PROMPTS_KEPT]
        result = timed_model_call("kitchen", self.step, self.request_id,
                                  lambda: self._call(messages, prompt, response_model), player_id=self.player_id)
        return result.text

    def _call(self, messages, prompt: str, response_model) -> ModelResult:
        if self._inner is None:
            text = _fill_pantry(fake_reply("kitchen", self.step), self.usable)
            return ModelResult(text=text, input_tokens=max(1, len(prompt) // 4),
                               output_tokens=max(1, len(text) // 4), model=FAKE_MODEL_NAME)
        before = self._inner.get_token_usage_summary()
        try:
            reply = self._inner.call(messages, response_model=response_model)
        except Exception as exc:
            if "timeout" in type(exc).__name__.lower():
                raise ModelTimeout(f"model timed out ({self.step})") from exc
            raise ModelError(f"model call failed ({self.step}): {type(exc).__name__}") from exc
        after = self._inner.get_token_usage_summary()
        text = reply.model_dump_json() if hasattr(reply, "model_dump_json") else str(reply)
        return ModelResult(
            text=text,
            input_tokens=after.prompt_tokens - before.prompt_tokens,
            output_tokens=after.completion_tokens - before.completion_tokens,
            model=llm_settings()["LLM_MODEL"],
        )


def make_llm(step: str, *, usable: list[str] | None = None, request_id: str | None = None,
             player_id: str | None = None) -> KitchenLLM:
    model_name = FAKE_MODEL_NAME if is_fake() else llm_settings()["LLM_MODEL"]
    return KitchenLLM(model=model_name, step=step, usable=usable or [], request_id=request_id,
                      player_id=player_id, temperature=0.2 if step != "recipe" else 0.7)
