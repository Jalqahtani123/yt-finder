"""Anthropic, OpenAI, Gemini, OpenRouter and Ollama adapters."""

from __future__ import annotations

import base64
import time
from typing import Any

import anthropic
import httpx

from .base import LLMError, LLMRequest, LLMResponse

DEFAULT_MODELS = {
    "anthropic": "claude-opus-5-6",
    "openai": "gpt-5-mini",
    "gemini": "gemini-flash-latest",
    "openrouter": "openrouter/auto",
    "ollama": "llama3.1",
}
OPENAI_URL = "https://api.openai.com/v1"
OPENROUTER_URL = "https://openrouter.ai/api/v1"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta"


def _b64(image: bytes) -> str:
    return base64.b64encode(image).decode()


class AnthropicProvider:
    name = "anthropic"
    # Models that accept `effort` and server-side refusal fallbacks.
    _MODERN = ("claude-opus-5", "claude-sonnet-5-5", "claude-sonnet-5-6", "claude-fable-5-1", "claude-fable-5-2")

    def __init__(self, api_key: str, model: str = "", timeout: float = 120.0, client: Any = None) -> None:
        self.model = model or DEFAULT_MODELS["anthropic"]
        self._client = client or anthropic.Anthropic(api_key=api_key, timeout=timeout)

    def complete(self, request: LLMRequest) -> LLMResponse:
        content: list[dict[str, Any]] = [
            {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": _b64(img)}}
            for img in request.images
        ]
        content.append({"type": "text", "text": request.prompt})
        params: dict[str, Any] = {
            "model": self.model,
            "max_tokens": request.max_tokens,
            "system": request.system,
            "messages": [{"role": "user", "content": content}],
        }
        started = time.perf_counter()
        try:
            if self.model.startswith(self._MODERN):
                response = self._client.beta.messages.create(
                    **params,
                    output_config={"effort": "medium"},
                    betas=["server-side-fallback-2026-07-01"],
                    fallbacks="default",
                )
            else:
                response = self._client.messages.create(**params)
        except anthropic.AuthenticationError as exc:
            raise LLMError("Anthropic rejected the API key") from exc
        except anthropic.NotFoundError as exc:
            raise LLMError(f"Anthropic has no model named {self.model}") from exc
        except anthropic.RateLimitError as exc:
            raise LLMError("Anthropic rate limit reached", retryable=True) from exc
        except anthropic.APIStatusError as exc:
            raise LLMError(f"Anthropic error {exc.status_code}: {exc.message}"[:300]) from exc
        except anthropic.APIConnectionError as exc:
            raise LLMError("Anthropic is unreachable", retryable=True) from exc
        if response.stop_reason == "refusal":
            raise LLMError("The model declined this request")
        if response.stop_reason == "max_tokens":
            raise LLMError("The reply was cut off at the token limit")
        return LLMResponse(
            text="".join(b.text for b in response.content if b.type == "text"),
            model=response.model,
            latency_ms=int((time.perf_counter() - started) * 1000),
            input_tokens=response.usage.input_tokens,
            output_tokens=response.usage.output_tokens,
        )

    def list_models(self) -> list[str]:
        try:
            return [m.id for m in self._client.models.list(limit=100)]
        except anthropic.AuthenticationError as exc:
            raise LLMError("Anthropic rejected the API key") from exc
        except anthropic.APIError as exc:
            raise LLMError("Could not list Anthropic models") from exc


class _HttpProvider:
    name = ""

    def __init__(self, http: httpx.Client, base_url: str, model: str, headers: dict[str, str], timeout: float):
        self.http, self.base_url, self.headers, self.timeout = http, base_url.rstrip("/"), headers, timeout
        self.model = model or DEFAULT_MODELS[self.name]

    def _call(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        label = self.name.capitalize()
        try:
            response = self.http.request(
                method, f"{self.base_url}{path}", headers=self.headers, timeout=self.timeout, **kwargs
            )
        except httpx.TimeoutException as exc:
            raise LLMError(f"{label} timed out", retryable=True) from exc
        except httpx.HTTPError as exc:
            raise LLMError(f"{label} is unreachable at {self.base_url}", retryable=True) from exc
        if response.status_code >= 400:
            try:
                error = response.json().get("error")
                detail = error.get("message", "") if isinstance(error, dict) else str(error or "")
            except (ValueError, AttributeError):
                detail = ""
            raise LLMError(
                f"{label} error {response.status_code}: {detail or 'no detail given'}"[:300],
                retryable=response.status_code in (429, 500, 502, 503),
            )
        try:
            return response.json()
        except ValueError as exc:
            raise LLMError(f"{label} returned something that is not JSON") from exc


class OpenAIProvider(_HttpProvider):
    name = "openai"
    _token_param = "max_completion_tokens"

    def complete(self, request: LLMRequest) -> LLMResponse:
        content: list[dict[str, Any]] = [{"type": "text", "text": request.prompt}]
        content += [
            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{_b64(img)}"}} for img in request.images
        ]
        started = time.perf_counter()
        data = self._call(
            "POST",
            "/chat/completions",
            json={
                "model": self.model,
                self._token_param: request.max_tokens,
                "messages": [
                    {"role": "system", "content": request.system},
                    {"role": "user", "content": content if request.images else request.prompt},
                ],
            },
        )
        choices = data.get("choices") or []
        text = (choices[0].get("message") or {}).get("content") if choices else None
        if not text:
            raise LLMError(f"{self.name.capitalize()} returned an empty reply")
        usage = data.get("usage") or {}
        return LLMResponse(
            text=text,
            model=data.get("model", self.model),
            latency_ms=int((time.perf_counter() - started) * 1000),
            input_tokens=usage.get("prompt_tokens", 0),
            output_tokens=usage.get("completion_tokens", 0),
        )

    def list_models(self) -> list[str]:
        return sorted(m["id"] for m in self._call("GET", "/models").get("data", []))


class OpenRouterProvider(OpenAIProvider):
    name = "openrouter"
    _token_param = "max_tokens"


class GeminiProvider(_HttpProvider):
    name = "gemini"

    def complete(self, request: LLMRequest) -> LLMResponse:
        parts: list[dict[str, Any]] = [
            {"inline_data": {"mime_type": "image/jpeg", "data": _b64(img)}} for img in request.images
        ]
        parts.append({"text": request.prompt})
        started = time.perf_counter()
        data = self._call(
            "POST",
            f"/models/{self.model}:generateContent",
            json={
                "system_instruction": {"parts": [{"text": request.system}]},
                "contents": [{"role": "user", "parts": parts}],
                "generationConfig": {"maxOutputTokens": request.max_tokens},
            },
        )
        candidates = data.get("candidates") or []
        if not candidates:
            raise LLMError("Gemini returned no candidates (the prompt may have been blocked)")
        text = "".join(
            p.get("text", "") for p in candidates[0].get("content", {}).get("parts", []) if not p.get("thought")
        )
        if not text:
            raise LLMError("Gemini returned an empty reply")
        usage = data.get("usageMetadata") or {}
        return LLMResponse(
            text=text,
            model=data.get("modelVersion", self.model),
            latency_ms=int((time.perf_counter() - started) * 1000),
            input_tokens=usage.get("promptTokenCount", 0),
            output_tokens=usage.get("candidatesTokenCount", 0),
        )

    def list_models(self) -> list[str]:
        models = self._call("GET", "/models?pageSize=200").get("models", [])
        return sorted(
            m["name"].removeprefix("models/")
            for m in models
            if "generateContent" in m.get("supportedGenerationMethods", [])
        )


class OllamaProvider(_HttpProvider):
    name = "ollama"

    def complete(self, request: LLMRequest) -> LLMResponse:
        message: dict[str, Any] = {"role": "user", "content": request.prompt}
        if request.images:
            message["images"] = [_b64(img) for img in request.images]
        started = time.perf_counter()
        data = self._call(
            "POST",
            "/api/chat",
            json={
                "model": self.model,
                "stream": False,
                "messages": [{"role": "system", "content": request.system}, message],
            },
        )
        text = (data.get("message") or {}).get("content", "")
        if not text:
            raise LLMError("Ollama returned an empty reply")
        return LLMResponse(
            text=text,
            model=data.get("model", self.model),
            latency_ms=int((time.perf_counter() - started) * 1000),
            input_tokens=data.get("prompt_eval_count", 0),
            output_tokens=data.get("eval_count", 0),
        )

    def list_models(self) -> list[str]:
        return sorted(m["name"] for m in self._call("GET", "/api/tags").get("models", []))


def build_provider(name: str, credentials: dict[str, Any], http: httpx.Client, timeout: float = 120.0):
    """Return a provider, or None when AI is not configured."""
    key, model = credentials.get("api_key", ""), credentials.get("model", "")
    if name == "ollama":
        return OllamaProvider(http, credentials.get("base_url") or "http://localhost:11434", model, {}, timeout)
    if not key:
        return None
    if name == "anthropic":
        return AnthropicProvider(key, model, timeout)
    if name == "openai":
        url = credentials.get("base_url") or OPENAI_URL
        return OpenAIProvider(http, url, model, {"Authorization": f"Bearer {key}"}, timeout)
    if name == "openrouter":
        return OpenRouterProvider(
            http, OPENROUTER_URL, model, {"Authorization": f"Bearer {key}", "X-Title": "ScoutOS"}, timeout
        )
    if name == "gemini":
        return GeminiProvider(http, GEMINI_URL, model, {"x-goog-api-key": key}, timeout)
    return None
