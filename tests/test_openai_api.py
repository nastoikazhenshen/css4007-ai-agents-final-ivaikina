"""Offline contract tests for the real OpenAI Chat Completions adapter."""
import io
import json
import urllib.error
from unittest.mock import patch

import pytest

from agent.openai_client import ALLOWED_MODELS, OpenAIClient
from agent.openrouter_client import MissingKey, ModelUnavailable, ProviderError
from agent.tools_impl import TOOL_SPECS


class FakeResponse:
    def __init__(self, payload):
        self.body = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, max_bytes):
        return self.body


def test_openai_api_native_function_calls_use_existing_tool_schema():
    data = {
        "id": "demo-test",
        "model": ALLOWED_MODELS[0],
        "usage": {"prompt_tokens": 110, "completion_tokens": 45, "total_tokens": 155},
        "choices": [{"finish_reason": "tool_calls", "message": {
            "role": "assistant", "content": None,
            "tool_calls": [{"id": "call_demo", "type": "function",
                            "function": {"name": "inspect_tender", "arguments": "{}"}}]
        }}]
    }
    captured = []
    def fake_urlopen(req, timeout):
        captured.append(req)
        return FakeResponse(data)

    with patch("urllib.request.urlopen", side_effect=fake_urlopen):
        result = OpenAIClient(api_key="fake-test-key").complete(
            ALLOWED_MODELS[0], [{"role": "user", "content": "Inspect tender"}],
            tools=TOOL_SPECS)
    sent = json.loads(captured[0].data.decode("utf-8"))
    assert captured[0].full_url == "https://api.openai.com/v1/chat/completions"
    assert sent["tool_choice"] == "auto"
    assert len(sent["tools"]) == 7
    assert result.message["tool_calls"][0]["function"]["name"] == "inspect_tender"
    assert result.usage["total_tokens"] == 155
    assert result.cost_usd is None


def test_openai_key_required_and_model_allowlisted():
    with pytest.raises(MissingKey):
        OpenAIClient(api_key="").complete(ALLOWED_MODELS[0], [])
    with pytest.raises(ModelUnavailable):
        OpenAIClient(api_key="unused").complete("unapproved-model", [])


def test_openai_http_error_does_not_leak_provider_error_body():
    err = urllib.error.HTTPError(
        "https://api.openai.com/v1/chat/completions", 401, "Unauthorized",
        {}, io.BytesIO(b"secret-provider-response"))
    with patch("urllib.request.urlopen", side_effect=err):
        with pytest.raises(ProviderError) as raised:
            OpenAIClient(api_key="fake-test-key").complete(ALLOWED_MODELS[0], [])
    assert "401" in str(raised.value)
    assert "secret-provider-response" not in str(raised.value)


def test_after_two_real_tool_observations_force_json_final():
    data = {
        "id": "demo-final",
        "model": ALLOWED_MODELS[0],
        "usage": {"prompt_tokens": 300, "completion_tokens": 55, "total_tokens": 355},
        "choices": [{"finish_reason": "stop", "message": {
            "role": "assistant", "content": '{"title": "Evidence-based review", "evidence": []}'
        }}]
    }
    requests = []
    def respond(req, timeout):
        requests.append(json.loads(req.data.decode("utf-8")))
        return FakeResponse(data)

    messages = [
        {"role": "system", "content": "Return JSON only."},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "a", "type": "function",
            "function": {"name": "inspect_tender", "arguments": "{}"}}]},
        {"role": "tool", "tool_call_id": "a", "content": '{"status":"success"}'},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "b", "type": "function",
            "function": {"name": "verify_status_and_deadline", "arguments": "{}"}}]},
        {"role": "tool", "tool_call_id": "b", "content": '{"status":"partial"}'},
    ]
    with patch("urllib.request.urlopen", side_effect=respond):
        result = OpenAIClient(api_key="fake-test-key", finalize_after_tool_results=2).complete(
            ALLOWED_MODELS[0], messages, tools=TOOL_SPECS)
    assert requests[0]["response_format"] == {"type": "json_object"}
    assert requests[0]["tool_choice"] == "none"
    assert "tools" not in requests[0]
    assert json.loads(result.message["content"])["title"] == "Evidence-based review"


def test_first_two_steps_still_allow_native_tool_selection():
    data = {
        "model": ALLOWED_MODELS[0], "usage": {"prompt_tokens": 10, "completion_tokens": 10, "total_tokens": 20},
        "choices": [{"finish_reason": "tool_calls", "message": {"role": "assistant", "content": None,
            "tool_calls": [{"id": "a", "type": "function",
                            "function": {"name": "inspect_tender", "arguments": "{}"}}]}}]
    }
    requests = []
    def respond(req, timeout):
        requests.append(json.loads(req.data.decode("utf-8")))
        return FakeResponse(data)
    with patch("urllib.request.urlopen", side_effect=respond):
        OpenAIClient(api_key="fake-test-key", finalize_after_tool_results=2).complete(
            ALLOWED_MODELS[0], [{"role": "user", "content": "Check this tender"}], tools=TOOL_SPECS)
    assert requests[0]["tool_choice"] == "auto"
    assert "response_format" not in requests[0]
