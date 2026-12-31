from __future__ import annotations

import asyncio
import json
import logging
from datetime import UTC, datetime

import pytest
from alembic import command
from sqlalchemy import inspect, text

from scoutos.core.clock import next_pacific_midnight, pacific_day
from scoutos.core.crypto import Crypto, DecryptionError, mask
from scoutos.core.events import Event, EventBus, emit
from scoutos.db.migrate import alembic_config
from scoutos.db.models import Integration, Workspace
from scoutos.logging_setup import RedactingFormatter

REQUIRED_TABLES = {
    "workspaces",
    "users",
    "audit_logs",
    "integrations",
    "campaigns",
    "queries",
    "creators",
    "creator_videos",
    "browser_sessions",
    "feedback_events",
    "ai_feedback_rules",
    "quota_usage",
    "activity_logs",
    "competitors",
    "outreach_messages",
    "pitch_templates",
    "promo_campaigns",
    "promo_snapshots",
    "telemetry_events",
    "dnc_list",
    "fraud_blacklist",
    "launch_waves",
}


def test_migrations_create_schema_in_wal_mode_and_match_models(ctx):
    assert set(inspect(ctx.db.engine).get_table_names()) >= REQUIRED_TABLES
    with ctx.db.engine.connect() as conn:
        assert conn.execute(text("PRAGMA journal_mode")).scalar() == "wal"
        assert conn.execute(text("PRAGMA foreign_keys")).scalar() == 1
    command.check(alembic_config(str(ctx.db.engine.url)))  # raises if models drifted from migrations


def test_checkpoint_empties_the_wal(ctx, workspace):
    wal = ctx.db.path.with_name(ctx.db.path.name + "-wal")
    assert wal.stat().st_size > 0
    ctx.db.checkpoint()
    assert wal.stat().st_size == 0


def test_pacific_day_boundary_follows_daylight_saving():
    assert str(pacific_day(datetime(2026, 1, 15, 7, 59, tzinfo=UTC))) == "2026-01-14"
    assert str(pacific_day(datetime(2026, 1, 15, 8, 0, tzinfo=UTC))) == "2026-01-15"
    assert str(pacific_day(datetime(2026, 7, 15, 7, 0, tzinfo=UTC))) == "2026-07-15"
    assert next_pacific_midnight(datetime(2026, 7, 15, 12, tzinfo=UTC)) == datetime(2026, 7, 16, 7, tzinfo=UTC)


def test_secrets_are_encrypted_at_rest_and_masked(ctx, workspace):
    with ctx.db.session() as s:
        ctx.store.save(s, workspace.id, "youtube", {"api_key": "super-secret-value-1234"})
    raw = ctx.db.path.read_bytes() + ctx.db.path.with_name(ctx.db.path.name + "-wal").read_bytes()
    assert b"super-secret-value" not in raw
    with ctx.db.session() as s:
        assert ctx.store.credentials(s, workspace.id, "youtube")["api_key"] == "super-secret-value-1234"
        item = next(i for i in ctx.store.catalog(s, s.get_one(Workspace, workspace.id)) if i["id"] == "youtube")
    assert item["values"]["api_key"] == "••••••••1234"
    assert mask("short") == "••••••••"


def test_wrong_encryption_key_is_reported_not_crashed(ctx, workspace):
    with ctx.db.session() as s:
        ctx.store.save(s, workspace.id, "youtube", {"api_key": "k" * 20})
    other = Crypto("A" * 43 + "=")
    with ctx.db.session() as s, pytest.raises(DecryptionError):
        other.decrypt_json(s.query(Integration).one().secrets_enc)


def test_logs_never_contain_credentials():
    formatter = RedactingFormatter("%(message)s")
    samples = [
        "calling with api_key=abc123def456",
        'body {"password": "hunter2hunter2"}',
        "Authorization: Bearer eyJhbGciOi.payload.sig",
        "key AIzaSyA1234567890abcdefghijklmn",
        "https://discord.com/api/webhooks/123/abcDEF",
        "https://api.telegram.org/bot123:ABCDEFGHIJKLMNOPQRSTUV/getMe",
    ]
    for sample in samples:
        out = formatter.format(logging.LogRecord("t", 20, "f", 1, sample, None, None))
        for leak in ("abc123", "hunter2", "eyJhbG", "AIzaSy", "abcDEF", "ABCDEFGH"):
            assert leak not in out, out


async def test_event_bus_streams_heartbeats_and_cleans_up():
    bus = EventBus()

    async def connected() -> bool:
        return False

    stream = bus.stream(1, connected, heartbeat=0.05)
    assert "event: ready" in await anext(stream)
    assert bus.subscriber_count == 1
    bus.publish(Event("other", 2, {}))  # another workspace: must not arrive
    await asyncio.to_thread(bus.publish, Event("creator.found", 1, {"n": 1}))
    chunk = await anext(stream)
    assert chunk.startswith("event: creator.found") and json.loads(chunk.split("data: ")[1]) == {"n": 1}
    assert await anext(stream) == ": keepalive\n\n"
    await stream.aclose()
    assert bus.subscriber_count == 0


def test_events_publish_only_after_commit(ctx):
    seen = []
    ctx.bus.on("ping", lambda e: seen.append(e.data))
    with pytest.raises(RuntimeError), ctx.db.session() as s:
        emit(s, 1, "ping", {"n": 1})
        raise RuntimeError
    assert seen == []
    with ctx.db.session() as s:
        s.execute(text("SELECT 1"))
        emit(s, 1, "ping", {"n": 2})
    assert seen == [{"n": 2}]
