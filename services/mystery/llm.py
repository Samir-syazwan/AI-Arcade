"""The model behind the suspects, room descriptions and case-file answers.

* ``LLM_PROVIDER=fake``: LangChain's ``GenericFakeChatModel`` replaying the
  fixed practice answers (it streams word by word, like a real model).
* any real provider (``openai``, ``anthropic``, ``gemini``, ``ollama``, ... see
  ``shared/model_providers.py``): ``ChatOpenAI`` against the vendor's
  OpenAI-compatible endpoint, with a timeout and bounded retries.

Every call goes through ``shared.logs.timed_model_call`` so it is logged and
recorded for the cost report. Prompts are kept only in an in-memory ring
(``PROMPTS``) for tests and evals; they are never written to the logs.
"""
from __future__ import annotations

from collections import deque

from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from mystery import config
from shared.arcade import is_fake, llm_settings
from shared.fake_model import FAKE_MODEL_NAME, ModelError, ModelTimeout, fake_reply
from shared.logs import timed_model_call
from shared.recorder import ModelResult

PROMPTS: deque[dict] = deque(maxlen=500)


def build_model(step: str):
    if is_fake():
        return GenericFakeChatModel(messages=iter([AIMessage(content=fake_reply("mystery", step))]))
    from langchain_openai import ChatOpenAI

    s = llm_settings()
    return ChatOpenAI(
        model=s["LLM_MODEL"],
        api_key=s["LLM_API_KEY"],
        base_url=s["LLM_BASE_URL"] or None,
        timeout=config.MODEL_TIMEOUT_SECONDS,
        max_retries=config.MODEL_MAX_RETRIES,
        stream_usage=True,
    )


def _text(message) -> str:
    content = message.content
    if isinstance(content, str):
        return content
    return "".join(part.get("text", "") if isinstance(part, dict) else str(part) for part in content)


def ask(step: str, system: str, user: str, *, request_id: str | None = None, player_id: str | None = None) -> ModelResult:
    """One model call. Raises ModelTimeout / ModelError on failure."""
    PROMPTS.append({"step": step, "text": f"{system}\n\n{user}"})
    messages = [SystemMessage(content=system), HumanMessage(content=user)]

    def call() -> ModelResult:
        try:
            model = build_model(step)
            reply = model.invoke(messages, config={"tags": [f"mystery:{step}"]})
        except (ModelError, TimeoutError):
            raise
        except Exception as exc:  # provider errors -> one friendly type
            if "timeout" in type(exc).__name__.lower():
                raise ModelTimeout(f"model timed out ({step})") from exc
            raise ModelError(f"model call failed ({step}): {type(exc).__name__}") from exc
        text = _text(reply).strip()
        usage = getattr(reply, "usage_metadata", None) or {}
        if is_fake():
            tin, tout, model_name = max(1, len(system + user) // 4), max(1, len(text) // 4), FAKE_MODEL_NAME
        else:
            tin, tout = int(usage.get("input_tokens", 0)), int(usage.get("output_tokens", 0))
            model_name = llm_settings()["LLM_MODEL"]
        return ModelResult(text=text, input_tokens=tin, output_tokens=tout, model=model_name)

    return timed_model_call("mystery", step, request_id, call, player_id=player_id)
