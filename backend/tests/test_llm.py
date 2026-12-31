from __future__ import annotations

import json
from types import SimpleNamespace

import httpx
import pytest
from conftest import FakeLLM
from pydantic import BaseModel

from scoutos.llm.base import LLMError, LLMRequest, complete_json, extract_json
from scoutos.llm.providers import AnthropicProvider, build_provider


class Answer(BaseModel):
    value: int


REPLIES = {
    "openai": {"model": "m", "choices": [{"message": {"content": "hi"}}], "usage": {"prompt_tokens": 3}},
    "openrouter": {"model": "m", "choices": [{"message": {"content": "hi"}}]},
    "gemini": {"candidates": [{"content": {"parts": [{"text": "x", "thought": True}, {"text": "hi"}]}}]},
    "ollama": {"message": {"content": "hi"}},
}


@pytest.mark.parametrize("name", REPLIES)
def test_http_providers(name):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json=REPLIES[name])

    http = httpx.Client(transport=httpx.MockTransport(handler))
    provider = build_provider(name, {"api_key": "k-test"}, http)
    reply = provider.complete(LLMRequest("sys", "prompt", images=[b"jpeg"]))
    assert reply.text == "hi"
    assert "k-test" not in str(seen[0].url)
    assert "anBlZw==" in seen[0].content.decode()  # the image was attached


def test_provider_errors_are_readable():
    http = httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(401, json={"error": {"message": "Incorrect API key"}}))
    )
    with pytest.raises(LLMError, match="401: Incorrect API key"):
        build_provider("openai", {"api_key": "k"}, http).complete(LLMRequest("s", "p"))
    assert build_provider("openai", {}, http) is None


class _Messages:
    def __init__(self, stop="end_turn"):
        self.stop, self.calls = stop, []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(
            stop_reason=self.stop,
            model=kwargs["model"],
            content=[SimpleNamespace(type="thinking"), SimpleNamespace(type="text", text="hi")],
            usage=SimpleNamespace(input_tokens=1, output_tokens=2),
        )


def test_anthropic_request_shape_and_refusal():
    beta, plain = _Messages(), _Messages()
    client = SimpleNamespace(messages=plain, beta=SimpleNamespace(messages=beta))
    assert AnthropicProvider("k", client=client).complete(LLMRequest("s", "p")).text == "hi"
    assert beta.calls[0]["fallbacks"] == "default" and "temperature" not in beta.calls[0]
    AnthropicProvider("k", "claude-haiku-4-5", client=client).complete(LLMRequest("s", "p"))
    assert "output_config" not in plain.calls[0]
    beta.stop = "refusal"
    with pytest.raises(LLMError, match="declined"):
        AnthropicProvider("k", client=client).complete(LLMRequest("s", "p"))


def test_extract_json_from_prose_and_fences():
    assert extract_json('Sure {not json} here: {"value": 1} done') == {"value": 1}
    assert extract_json('```json\n{"value": 2}\n```') == {"value": 2}


def test_complete_json_retries_once_then_fails():
    replies = iter(["nope", json.dumps({"value": 7})])
    llm = FakeLLM(lambda r: next(replies))
    assert complete_json(llm, LLMRequest("s", "p"), Answer)[0].value == 7
    assert "previous reply was invalid" in llm.requests[1].prompt
    with pytest.raises(LLMError, match="valid JSON"):
        complete_json(FakeLLM(lambda r: "nope"), LLMRequest("s", "p"), Answer)
