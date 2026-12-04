"""The model behind every Quiz Showdown agent: a Google ADK ``BaseLlm``.

* ``LLM_PROVIDER=fake``: deterministic practice answers. The question comes
  from ``shared.fake_model``; the fact checker and the professor pick the
  option whose text is the practice answer, the rookie always picks option 0
  and the joker option 3. The answer key is NOT passed to them: they find the
  text in the options they were shown, like a contestant who knows the fact.
* any real provider (``openai``, ``anthropic``, ``gemini``, ``ollama``, ... see
  ``shared/model_providers.py``): the vendor's OpenAI-compatible chat endpoint
  through the ``openai`` SDK, with a timeout and one retry. Settings a model
  refuses (temperature, JSON mode) are dropped once and remembered.

Every call is timed, logged and recorded with the provider's token counts.
"""
from __future__ import annotations

import json
import re
from typing import AsyncGenerator

from google.adk.models import BaseLlm, LlmRequest, LlmResponse
from google.genai import types

from quiz import rules
from shared.arcade import is_fake, llm_settings
from shared.fake_model import ANSWERS, FAKE_MODEL_NAME, ModelError, ModelTimeout, fake_reply
from shared.logs import REQUEST_ID, log_event, timed_model_call_async

# Some models (for example newer reasoning models) refuse a custom temperature or JSON mode with HTTP 400.
# The first such refusal turns that setting off for the rest of this process; the call is retried once
# without it. Code validates every reply, so JSON mode is a convenience, not a safety control.
_UNSUPPORTED: set[str] = set()
from shared.recorder import ModelResult

PROMPTS: list[dict] = []  # in-memory only, for tests and evals; never logged
MAX_PROMPTS_KEPT = 1000
OPTION_LINE = re.compile(r"^\s*([0-3])\.\s+(.+?)\s*$", re.M)
FAKE_PICKS = {"rookie": 0, "joker": 3}


def _text(content) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    return "\n".join(p.text for p in (content.parts or []) if getattr(p, "text", None))


def request_text(llm_request: LlmRequest) -> tuple[str, str]:
    """(system instruction, user contents) exactly as the agent sent them."""
    cfg = llm_request.config
    system = _text(cfg.system_instruction) if cfg and cfg.system_instruction else ""
    user = "\n".join(_text(c) for c in llm_request.contents or [])
    return system, user


class ArcadeLlm(BaseLlm):
    step: str = "quiz"            # question | fact | host | answer
    persona: str = ""             # rookie | professor | joker for contestants
    player_id: str | None = None

    async def generate_content_async(self, llm_request: LlmRequest, stream: bool = False) -> AsyncGenerator[LlmResponse, None]:
        system, user = request_text(llm_request)
        PROMPTS.append({"step": self.step, "persona": self.persona, "text": f"{system}\n\n{user}"})
        del PROMPTS[:-MAX_PROMPTS_KEPT]
        temperature = llm_request.config.temperature if llm_request.config else None
        wants_json = True  # every quiz agent replies with one JSON object; code validates it
        step_name = f"{self.step}:{self.persona}" if self.persona else self.step
        result = await timed_model_call_async(
            "quiz", step_name, REQUEST_ID.get(),
            lambda: self._call(system, user, temperature, wants_json), player_id=self.player_id)
        yield LlmResponse(
            content=types.Content(role="model", parts=[types.Part(text=result.text)]),
            usage_metadata=types.GenerateContentResponseUsageMetadata(
                prompt_token_count=result.input_tokens, candidates_token_count=result.output_tokens),
        )

    async def _call(self, system: str, user: str, temperature, wants_json: bool) -> ModelResult:
        if is_fake():
            text = self._fake(system)
            return ModelResult(text=text, input_tokens=max(1, len(system + user) // 4),
                               output_tokens=max(1, len(text) // 4), model=FAKE_MODEL_NAME)
        return await self._real(system, user, temperature, wants_json)

    def _fake(self, system: str) -> str:
        if self.step in {"question", "host"}:
            return fake_reply("quiz", self.step)
        text = fake_reply("quiz", "fact" if self.step == "fact" else "answer")  # raises in failure modes
        data = json.loads(text) if text.startswith("{") else None
        if data is None:
            return text  # FAKE_MODE=invalid
        options = {int(i): o for i, o in OPTION_LINE.findall(system)}
        practice = ANSWERS["quiz"]["question"]
        known = practice["options"][practice["correct"]]
        knows = next((i for i, o in options.items() if o == known), 0)
        pick = FAKE_PICKS.get(self.persona, knows)
        data["choice"] = pick
        return json.dumps(data)

    async def _real(self, system: str, user: str, temperature, wants_json: bool) -> ModelResult:
        import openai

        s = llm_settings()
        client = openai.AsyncOpenAI(api_key=s["LLM_API_KEY"], base_url=s["LLM_BASE_URL"] or None,
                                    timeout=rules.MODEL_TIMEOUT_SECONDS, max_retries=1)
        kwargs: dict = {"model": s["LLM_MODEL"],
                        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user or "Go."}]}
        if temperature is not None and "temperature" not in _UNSUPPORTED:
            kwargs["temperature"] = temperature
        if wants_json and "response_format" not in _UNSUPPORTED:
            kwargs["response_format"] = {"type": "json_object"}
        for attempt in (1, 2):
            try:
                resp = await client.chat.completions.create(**kwargs)
                break
            except openai.APITimeoutError as exc:
                raise ModelTimeout(f"model timed out ({self.step})") from exc
            except openai.BadRequestError as exc:
                detail = str(getattr(exc, "message", "") or exc)[:240]
                refused = [k for k in ("temperature", "response_format") if k in kwargs and k in detail.lower()]
                log_event("WARNING", "model_bad_request", game="quiz", step=self.step, detail=detail,
                          dropping=",".join(refused) or None)
                if attempt == 1 and refused:
                    for k in refused:
                        _UNSUPPORTED.add(k)
                        kwargs.pop(k, None)
                    continue
                raise ModelError(f"model call failed ({self.step}): BadRequestError") from exc
            except openai.OpenAIError as exc:
                raise ModelError(f"model call failed ({self.step}): {type(exc).__name__}") from exc
        usage = resp.usage
        return ModelResult(text=resp.choices[0].message.content or "",
                           input_tokens=usage.prompt_tokens if usage else 0,
                           output_tokens=usage.completion_tokens if usage else 0,
                           model=s["LLM_MODEL"])


def make_llm(step: str, persona: str = "", player_id: str | None = None) -> ArcadeLlm:
    name = FAKE_MODEL_NAME if is_fake() else llm_settings()["LLM_MODEL"]
    return ArcadeLlm(model=name, step=step, persona=persona, player_id=player_id)
