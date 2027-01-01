"""Application services wired together once, passed explicitly everywhere else."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Any
from uuid import uuid4

import httpx

from . import __version__
from .agents.transcripts import TranscriptFetcher, YouTubeTranscripts
from .config import Settings
from .core.clock import utcnow
from .core.crypto import Crypto
from .core.events import EventBus, attach_bus
from .core.security import LoginThrottle
from .db.models import Workspace
from .db.session import Database
from .integrations.store import IntegrationStore
from .llm.base import LLMProvider
from .llm.providers import build_provider
from .youtube.quota import QuotaTracker

if TYPE_CHECKING:
    from .discovery.engine import ScoutEngine
    from .discovery.source import DiscoverySource
    from .plugins.broker import Web


@dataclass
class AppContext:
    settings: Settings
    db: Database
    bus: EventBus
    crypto: Crypto
    http: httpx.Client
    store: IntegrationStore
    throttle: LoginThrottle = field(default_factory=LoginThrottle)
    engine: ScoutEngine | None = None
    services: dict[str, Any] = field(default_factory=dict)
    started_at: datetime = field(default_factory=utcnow)
    instance: str = field(default_factory=lambda: uuid4().hex)  # a new one after every restart
    # Tests replace these to run the whole app without a network.
    source_factory: Callable[[AppContext, Workspace], DiscoverySource | None] | None = None
    llm_factory: Callable[[AppContext, Workspace], LLMProvider | None] | None = None
    plugin_web: Web | None = None
    transcript_factory: Callable[[AppContext, Workspace], TranscriptFetcher] | None = None
    _captions: YouTubeTranscripts = field(default_factory=YouTubeTranscripts)

    @classmethod
    def build(cls, settings: Settings) -> AppContext:
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        db = Database(settings.database_path)
        bus = EventBus()
        attach_bus(db.sessions, bus)
        crypto = Crypto.from_settings(settings.encryption_key, settings.data_dir)
        http = httpx.Client(
            timeout=httpx.Timeout(30, connect=10),
            headers={"User-Agent": f"ScoutOS/{__version__}"},
            follow_redirects=False,
        )
        return cls(settings, db, bus, crypto, http, IntegrationStore(settings, crypto))

    def quota(self, workspace_id: int) -> QuotaTracker:
        return QuotaTracker(
            self.db, workspace_id, self.settings.yt_search_daily_limit, self.settings.yt_general_daily_limit
        )

    def source(self, workspace: Workspace) -> DiscoverySource | None:
        """Where creators come from: the YouTube API, synthetic data in demos, or None if unconfigured."""
        if self.source_factory:
            return self.source_factory(self, workspace)
        if workspace.is_demo:
            from .demo.source import DemoSource

            return DemoSource(workspace, self.quota(workspace.id))
        with self.db.session() as s:
            credentials = self.store.credentials(s, workspace.id, "youtube")
        if not credentials:
            return None
        from .youtube.client import YouTubeClient

        return YouTubeClient(credentials["api_key"], self.quota(workspace.id), self.http)

    def llm(self, workspace: Workspace) -> LLMProvider | None:
        if self.llm_factory:
            return self.llm_factory(self, workspace)
        name = self.store.active_ai(workspace)
        if name == "none" or workspace.is_demo:
            return None
        with self.db.session() as s:
            credentials = self.store.credentials(s, workspace.id, name)
        return build_provider(name, credentials, self.http, self.settings.llm_timeout_seconds) if credentials else None

    def transcripts(self, workspace: Workspace) -> TranscriptFetcher:
        if self.transcript_factory:
            return self.transcript_factory(self, workspace)
        if workspace.is_demo:
            from .demo.source import DemoTranscripts

            return DemoTranscripts(workspace)
        return self._captions  # shared, so a block is remembered between cycles

    def flag(self, workspace: Workspace, name: str) -> bool:
        """Feature toggles: the workspace setting if one was saved, else the environment default."""
        return bool(workspace.settings.get(name, getattr(self.settings, name)))

    def close(self) -> None:
        self.http.close()
        self.db.close()
