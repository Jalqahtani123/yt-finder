"""Provider-neutral LLM interface."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Protocol

from pydantic import BaseModel, ValidationError


class LLMError(RuntimeError):
    """A provider call failed. The message is safe to show to users."""

    def __init__(self, message: str, retryable: bool = False) -> None:
        super().__init__(message)
        self.retryable = retryable


@dataclass
class LLMRequest:
    system: str
    prompt: str
    images: list[bytes] = field(default_factory=list)  # JPEG
    max_tokens: int = 16_000


@dataclass
class LLMResponse:
    text: str
    model: str
    latency_ms: int
    input_tokens: int = 0
    output_tokens: int = 0


class LLMProvider(Protocol):
    name: str
    model: str

    def complete(self, request: LLMRequest) -> LLMResponse: ...
    def list_models(self) -> list[str]: ...


_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.S)


def extract_json(text: str) -> dict:
    """Models sometimes wrap JSON in prose or fences; take the first complete object."""
    fenced = _FENCE.search(text)
    candidate = fenced.group(1) if fenced else text
    decoder = json.JSONDecoder()
    for match in re.finditer(r"\{", candidate):
        try:
            value, _ = decoder.raw_decode(candidate[match.start() :])
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            return value
    raise ValueError("no JSON object in response")


def complete_json[T: BaseModel](provider: LLMProvider, request: LLMRequest, schema: type[T]) -> tuple[T, LLMResponse]:
    """Ask for JSON matching `schema`; one corrective retry, then a clear failure."""
    spec = json.dumps(schema.model_json_schema(), separators=(",", ":"))
    system = f"{request.system}\n\nReply with one JSON object and nothing else. It must match this schema:\n{spec}"
    prompt, problem = request.prompt, ""
    for _ in range(2):
        suffix = f"\n\nYour previous reply was invalid: {problem}. Reply with corrected JSON only." if problem else ""
        response = provider.complete(LLMRequest(system, prompt + suffix, request.images, request.max_tokens))
        try:
            return schema.model_validate(extract_json(response.text)), response
        except (ValueError, ValidationError) as exc:
            problem = str(exc)[:400]
    raise LLMError(f"{provider.name} did not return valid JSON for {schema.__name__}")
