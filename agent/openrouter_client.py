"""Minimal OpenRouter client: explicit free-only allowlist, no silent paid fallback.

Never logs or persists API keys or raw provider errors; model availability and
capability claims are checked live against /api/v1/models before inference.
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any

BASE_URL = "https://openrouter.ai/api/v1"
FREE_MODELS = (
    "nvidia/nemotron-3.5-super-vl:free",
    "google/gemma-4-26b-a4b-it:free",
)


class ModelUnavailable(RuntimeError):
    pass


class MissingKey(RuntimeError):
    pass


class ProviderError(RuntimeError):
    pass


def _numeric_zero(value: Any) -> bool:
    try:
        return float(value) == 0.0
    except (TypeError, ValueError):
        return False


def verify_model(model: str, entries: list[dict], *, image: bool = False, tools: bool = False) -> dict:
    """Fail closed on changing offerings or an absent/paid model."""
    if model not in FREE_MODELS or not model.endswith(":free"):
        raise ModelUnavailable("Model is not in the explicitly allowed free-model set")
    meta = next((x for x in entries if x.get("id") == model), None)
    if not meta:
        raise ModelUnavailable("Exact free model ID is not currently listed")
    prices = meta.get("pricing") or {}
    if not (_numeric_zero(prices.get("prompt")) and _numeric_zero(prices.get("completion"))):
        raise ModelUnavailable("Model's current API listing does not show zero token prices")
    if image and "image" not in (meta.get("architecture") or {}).get("input_modalities", []):
        raise ModelUnavailable("Model does not advertise image input")
    if tools and not {"tools", "tool_choice"}.issubset(set(meta.get("supported_parameters") or [])):
        raise ModelUnavailable("Model does not advertise native tool calling")
    return {
        "id": model,
        "name": meta.get("name"),
        "modalities": (meta.get("architecture") or {}).get("input_modalities", []),
        "tools_declared": "tools" in (meta.get("supported_parameters") or []),
        "zero_token_price": True,
        "max_completion_tokens": (meta.get("top_provider") or {}).get("max_completion_tokens"),
    }


@dataclass(frozen=True)
class Completion:
    model: str
    message: dict
    finish_reason: str | None
    usage: dict
    cost_usd: float | None
    elapsed_seconds: float
    response_id: str | None


class OpenRouterClient:
    supports_finalization=True
    supports_response_schema=True

    @staticmethod
    def estimate_input_tokens(messages,tools=None):
        # Conservative UTF-8 byte bound for text + framing margin; images use
        # a separate allowance, not their base64 length. Provider tokenizer
        # may differ; actual usage is still checked before more actions.
        cleaned=[];images=0
        for msg in messages:
            m=dict(msg)
            if isinstance(m.get('content'),list):
                parts=[]
                for part in m['content']:
                    if part.get('type')=='image_url':images+=1
                    else:parts.append(part)
                m['content']=parts
            cleaned.append(m)
        return len(json.dumps({'messages':cleaned,'tools':tools or []},ensure_ascii=False).encode('utf-8'))+512+128*len(messages)+8192*images

    def __init__(self, *, api_key: str | None = None, timeout: float = 45.0):
        self._api_key = api_key if api_key is not None else os.environ.get("OPENROUTER_API_KEY")
        self.timeout = min(max(timeout, 1), 120)
        self._catalog: list[dict] | None = None
        self._paused_models=set()

    def _request(self, url: str, *, payload: dict | None = None, auth: bool = False) -> dict:
        if auth and not self._api_key:
            raise MissingKey("OPENROUTER_API_KEY is not configured")
        headers = {"Accept": "application/json", "Content-Type": "application/json"}
        if auth:
            headers["Authorization"] = "Bearer " + self._api_key
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
        req = urllib.request.Request(url, headers=headers, data=body, method="POST" if body else "GET")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read(5_000_000)
            answer = json.loads(raw)
            if not isinstance(answer, dict):
                raise ProviderError("OpenRouter returned a non-object response")
            if answer.get("error"):
                raise ProviderError("OpenRouter returned an API error")
            return answer
        except urllib.error.HTTPError as exc:
            # Do not echo provider response: it may contain a request or user data.
            raise ProviderError(f"OpenRouter HTTP {exc.code}") from None
        except (urllib.error.URLError, TimeoutError) as exc:
            raise ProviderError(f"OpenRouter network error: {type(exc).__name__}") from None
        except (json.JSONDecodeError, ValueError):
            raise ProviderError("OpenRouter returned invalid JSON") from None

    def catalog(self, *, refresh: bool = False) -> list[dict]:
        if self._catalog is None or refresh:
            obj = self._request(BASE_URL + "/models")
            if not isinstance(obj.get("data"), list):
                raise ProviderError("OpenRouter models response has no data array")
            self._catalog = obj["data"]
        return self._catalog

    def check(self, model: str, *, image: bool = False, tools: bool = False) -> dict:
        return verify_model(model, self.catalog(), image=image, tools=tools)

    def complete(self, model: str, messages: list[dict], *, tools: list[dict] | None = None,
                 max_tokens: int = 800, image: bool = False, response_schema=None) -> Completion:
        if model in self._paused_models:raise ProviderError('OpenRouter HTTP 429 (model paused for this run)')
        self.check(model, image=image, tools=bool(tools))
        meta=next(x for x in self.catalog() if x.get("id")==model)
        parameters=set(meta.get("supported_parameters") or [])
        # Never use implicit model selection, default paid models, or automatic paid fallbacks.
        request = {"model": model, "messages": messages, "max_tokens": max_tokens,
                   "temperature": 0, "provider": {"allow_fallbacks": False}}
        if tools:
            request.update(tools=tools, tool_choice="auto")
        elif messages and any("JSON" in str(m.get("content","")) for m in messages):
            # Do not let hidden reasoning consume the entire compact JSON budget.
            if "reasoning" in parameters:request["reasoning"]={"enabled":False}
            if response_schema and "structured_outputs" in parameters:
                request["response_format"]={"type":"json_schema","json_schema":{"name":"tender_final","strict":True,"schema":response_schema}}
            elif "response_format" in parameters:request["response_format"]={"type":"json_object"}
            request["provider"]["require_parameters"]=True
        begin = time.monotonic()
        try:obj = self._request(BASE_URL + "/chat/completions", payload=request, auth=True)
        except ProviderError as exc:
            if 'HTTP 429' in str(exc):self._paused_models.add(model)
            raise
        elapsed = round(time.monotonic() - begin, 3)
        choices = obj.get("choices") or []
        if not choices or not isinstance(choices[0].get("message"), dict):
            raise ProviderError("OpenRouter completion has no model message")
        usage = obj.get("usage") or {}
        # The response field may be absent. Never substitute model-advertised $0
        # as though the API returned a per-request cost measurement.
        cost = usage.get("cost")
        try: cost = float(cost) if cost is not None else None
        except (ValueError, TypeError): cost = None
        if cost is not None and cost > 0:
            raise ProviderError("Provider reported nonzero cost; free-only policy violated")
        return Completion(model=obj.get("model") or model,
                          message=choices[0]["message"],
                          finish_reason=choices[0].get("finish_reason"),
                          usage={key: usage[key] for key in ("prompt_tokens", "completion_tokens", "total_tokens") if key in usage},
                          cost_usd=cost, elapsed_seconds=elapsed,
                          response_id=obj.get("id"))


def check_free_translation():
    """Test the configured endpoint without sending any tender data."""
    client=OpenRouterClient(timeout=12)
    try:
        catalog=client.catalog()
    except ProviderError:
        return {'status':'catalog_unavailable','models':[]}
    models=[]
    for model in FREE_MODELS:
        try:
            verify_model(model,catalog)
            models.append(model)
        except ModelUnavailable:
            continue
    if not models:
        return {'status':'no_free_model','models':models}
    if not os.getenv('OPENROUTER_API_KEY'):
        return {'status':'missing_key','models':models}
    messages=[{'role':'system','content':'Translate into English. Return JSON with a single key translation.'},
              {'role':'user','content':'Hola'}]
    schema={'type':'object','properties':{'translation':{'type':'string'}},
            'required':['translation'],'additionalProperties':False}
    status='invalid_translation'
    for model in models:
        try:
            result=client.complete(model,messages,max_tokens=128,response_schema=schema)
            from agent.card_presentation import parse_json_object
            answer=parse_json_object(result.message.get('content'))
            if str(answer.get('translation','')).strip().strip('!.').lower() in ('hello','hi'):
                return {'status':'ok','models':models,'model':result.model}
        except ValueError:
            status='invalid_translation'
        except ProviderError as exc:
            if 'nonzero cost' in str(exc):
                return {'status':'pricing_error','models':models}
            code=re.search(r'HTTP (\d{3})',str(exc))
            status='http_'+code[1] if code else 'request_failed'
            if status in ('http_401','http_402','http_403'):
                break
    return {'status':status,'models':models}
