from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from scoutos.config import Settings
from scoutos.context import AppContext
from scoutos.db.migrate import upgrade
from scoutos.llm.base import LLMRequest, LLMResponse
from scoutos.main import create_app
from scoutos.presets.loader import create_workspace

PASSWORD = "correct-horse-battery"


class FakeLLM:
    """Answers each prompt with the first scripted reply whose key appears in the system prompt."""

    name = "fake"
    model = "fake-1"

    def __init__(self, replies: dict[str, str] | Callable[[LLMRequest], str]) -> None:
        self.replies = replies
        self.requests: list[LLMRequest] = []

    def complete(self, request: LLMRequest) -> LLMResponse:
        self.requests.append(request)
        if callable(self.replies):
            text = self.replies(request)
        else:
            text = next(v for k, v in self.replies.items() if k in request.system)
        return LLMResponse(text=text, model=self.model, latency_ms=5)

    def list_models(self) -> list[str]:
        return [self.model]


def make_settings(tmp_path: Path, **overrides) -> Settings:
    values = {
        "data_dir": tmp_path / "data",
        "encryption_key": Fernet.generate_key().decode(),
        "log_level": "WARNING",
        "scheduler_enabled": False,
        "browser_executable_path": os.environ.get("BROWSER_EXECUTABLE_PATH", ""),
        **overrides,
    }
    return Settings(_env_file=None, **values)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return make_settings(tmp_path)


@pytest.fixture
def ctx(settings: Settings):
    context = AppContext.build(settings)
    upgrade(context.db)
    yield context
    context.close()


@pytest.fixture
def workspace(ctx: AppContext):
    with ctx.db.session() as s:
        return create_workspace(
            s,
            name="Test",
            preset_id="indie_games",
            product_name="Lantern Hollow",
            product_pitch="A cozy mystery.",
            sender_name="Sam",
            target_languages=["en"],
            target_regions=["US", "GB"],
        )


@pytest.fixture
def client(settings: Settings):
    with TestClient(create_app(settings)) as test_client:
        yield test_client


@pytest.fixture
def admin(client: TestClient) -> TestClient:
    assert client.post("/api/auth/setup", json={"username": "owner", "password": PASSWORD}).status_code == 201
    body = {"name": "Main", "preset": "indie_games", "product_name": "Lantern Hollow", "target_languages": ["en"]}
    assert client.post("/api/workspaces", json=body).status_code == 201
    return client


@pytest.fixture
def demo(client: TestClient) -> TestClient:
    assert client.post("/api/onboarding/demo", json={"preset": "indie_games"}).status_code == 201
    return client
