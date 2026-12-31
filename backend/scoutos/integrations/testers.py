"""Connection tests. Every test is read-only: none sends a message or writes a record."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

import httpx

from ..context import AppContext
from ..db.models import Workspace
from ..llm.base import LLMError, LLMRequest
from ..llm.providers import build_provider
from ..youtube.client import YouTubeClient, YouTubeError
from ..youtube.quota import QuotaExhausted
from .registry import AI_PROVIDERS


class TestFailed(RuntimeError):
    __test__ = False


Tester = Callable[[AppContext, Workspace, dict[str, Any]], str]
TESTERS: dict[str, Tester] = {}


def tester(provider: str) -> Callable[[Tester], Tester]:
    def register(fn: Tester) -> Tester:
        TESTERS[provider] = fn
        return fn

    return register


def _ai(name: str) -> Tester:
    def run(ctx: AppContext, workspace: Workspace, credentials: dict[str, Any]) -> str:
        provider = build_provider(name, credentials, ctx.http, ctx.settings.llm_timeout_seconds)
        if provider is None:
            raise TestFailed("Add an API key first")
        reply = provider.complete(LLMRequest("Answer in one word.", "Reply with the word ready."))
        return f"{reply.model} replied in {reply.latency_ms:,} ms"

    return run


for _name in AI_PROVIDERS:
    TESTERS[_name] = _ai(_name)


@tester("youtube")
def _youtube(ctx: AppContext, workspace: Workspace, credentials: dict[str, Any]) -> str:
    YouTubeClient(credentials["api_key"], ctx.quota(workspace.id), ctx.http, max_attempts=1).ping()
    return "The key works and YouTube Data API v3 is enabled"


def run_test(
    ctx: AppContext, workspace: Workspace, provider: str, credentials: dict[str, Any]
) -> tuple[bool, str, int]:
    started = time.perf_counter()
    try:
        ok, message = True, TESTERS[provider](ctx, workspace, credentials)
    except (TestFailed, LLMError, YouTubeError, QuotaExhausted) as exc:
        ok, message = False, str(exc)
    except httpx.TimeoutException:
        ok, message = False, "The server took too long to answer"
    except httpx.HTTPError as exc:
        ok, message = False, f"Could not connect ({type(exc).__name__})"
    except OSError as exc:
        ok, message = False, f"Could not connect: {exc.strerror or type(exc).__name__}"
    return ok, message, int((time.perf_counter() - started) * 1000)
