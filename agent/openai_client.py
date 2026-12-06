"""OpenAI Chat Completions adapter for the classroom agent's native tool loop.

Requires an OpenAI *platform API* key, not a ChatGPT subscription/session.
Does not log keys, prompts, or raw provider error payloads.
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request

from .openrouter_client import Completion, MissingKey, ModelUnavailable, ProviderError

BASE_URL = "https://api.openai.com/v1/chat/completions"
ALLOWED_MODELS = ("gpt-4.1-mini",)


class OpenAIClient:
    def __init__(self, *, api_key: str | None = None, timeout: float = 45.0,\n                 finalize_after_tool_results: int | None = None):
        self._api_key = api_key if api_key is not None else os.environ.get("OPENAI_API_KEY")
        self.timeout = min(max(float(timeout), 1), 120)\n        if finalize_after_tool_results is not None and finalize_after_tool_results < 1:\n            raise ValueError('finalize_after_tool_results must be positive')\n        self.finalize_after_tool_results = finalize_after_tool_results

    def complete(self, model: str, messages: list[dict], *, tools: list[dict] | None = None,
                 max_tokens: int = 800, image: bool = False) -> Completion:
        if model not in ALLOWED_MODELS:
            raise ModelUnavailable("Model is not in classroom OpenAI model allowlist")
        if not self._api_key:
            raise MissingKey("OPENAI_API_KEY is not configured")
        body = {
            "model": model,
            "messages": messages,
            "max_completion_tokens": max_tokens,
            "temperature": 0,
        }
        # Let the model select tools first; finalize after real observations.
        observed = sum(item.get("role") == "tool" for item in messages)
        finalize = (self.finalize_after_tool_results is not None
                    and observed >= self.finalize_after_tool_results)
        if tools and not finalize:
            body.update(tools=tools, tool_choice="auto")
        else:
            body["response_format"] = {"type": "json_object"}
        request = urllib.request.Request(
            BASE_URL,
            headers={
                "Authorization": "Bearer " + self._api_key,
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            method="POST",
        )
        started = time.monotonic()
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                obj = json.loads(response.read(3_000_000))
        except urllib.error.HTTPError as exc:
            # Error bodies can contain sensitive details. Do not output them.
            raise ProviderError("OpenAI HTTP " + str(exc.code)) from None
        except (urllib.error.URLError, TimeoutError) as exc:
            raise ProviderError("OpenAI network error: " + type(exc).__name__) from None
        except (json.JSONDecodeError, ValueError, TypeError) as exc:
            raise ProviderError("OpenAI returned an invalid JSON response") from None
        if not isinstance(obj, dict) or obj.get("error"):
            raise ProviderError("OpenAI API returned an error")
        choices = obj.get("choices") or []
        if not choices or not isinstance(choices[0].get("message"), dict):
            raise ProviderError("OpenAI completion has no assistant message")
        usage = obj.get("usage") or {}
        return Completion(
            model=obj.get("model") or model,
            message=choices[0]["message"],
            finish_reason=choices[0].get("finish_reason"),
            usage={k: usage[k] for k in ("prompt_tokens", "completion_tokens", "total_tokens")
                   if isinstance(usage.get(k), int)},
            # OpenAI Chat Completions does not normally return request cost.
            # Cost remains unknown rather than being fabricated as $0.
            cost_usd=None,
            elapsed_seconds=round(time.monotonic() - started, 3),
            response_id=obj.get("id"),
        )
