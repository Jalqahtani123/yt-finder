"""Database schema (SQLite, WAL)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import JSON, CheckConstraint, Date, ForeignKey, Index, MetaData, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from ..core.clock import utcnow
from .types import UTCDateTime

NAMING = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING)
    type_annotation_map = {
        datetime: UTCDateTime,
        date: Date,
        dict[str, Any]: JSON,
        list[Any]: JSON,
        list[str]: JSON,
    }


def _pk() -> Mapped[int]:
    return mapped_column(primary_key=True)


def _ws() -> Mapped[int]:
    return mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"), index=True)


def _created() -> Mapped[datetime]:
    return mapped_column(default=utcnow, index=True)


class Workspace(Base):
    __tablename__ = "workspaces"
    id: Mapped[int] = _pk()
    name: Mapped[str] = mapped_column(String(120))
    preset: Mapped[str] = mapped_column(String(40), default="custom")
    niche_description: Mapped[str] = mapped_column(Text, default="")
    product_name: Mapped[str] = mapped_column(String(160), default="")
    product_url: Mapped[str] = mapped_column(String(400), default="")
    product_pitch: Mapped[str] = mapped_column(Text, default="")
    sender_name: Mapped[str] = mapped_column(String(120), default="")
    keywords: Mapped[list[str]] = mapped_column(default=list)
    exclude_keywords: Mapped[list[str]] = mapped_column(default=list)
    target_languages: Mapped[list[str]] = mapped_column(default=list)
    target_regions: Mapped[list[str]] = mapped_column(default=list)
    min_subscribers: Mapped[int] = mapped_column(default=1_000)
    max_subscribers: Mapped[int] = mapped_column(default=500_000)
    min_avg_views: Mapped[int] = mapped_column(default=300)
    kpi_label: Mapped[str] = mapped_column(String(60), default="user")
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    settings: Mapped[dict[str, Any]] = mapped_column(default=dict)
    telemetry_token_enc: Mapped[str | None] = mapped_column(Text)
    telemetry_token_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    is_demo: Mapped[bool] = mapped_column(default=False)
    onboarded: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = _created()


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = _pk()
    username: Mapped[str] = mapped_column(String(60), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), default="READ_ONLY")
    is_active: Mapped[bool] = mapped_column(default=True)
    session_version: Mapped[int] = mapped_column(default=1)
    workspace_id: Mapped[int | None] = mapped_column(ForeignKey("workspaces.id", ondelete="SET NULL"))
    last_login_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = _created()


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[int] = _pk()
    workspace_id: Mapped[int | None] = mapped_column(index=True)
    user_id: Mapped[int | None]
    actor: Mapped[str] = mapped_column(String(80))
    action: Mapped[str] = mapped_column(String(80), index=True)
    entity_type: Mapped[str] = mapped_column(String(40), default="")
    entity_id: Mapped[str | None] = mapped_column(String(80))
    detail: Mapped[dict[str, Any]] = mapped_column(default=dict)
    ip: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = _created()


class Integration(Base):
    __tablename__ = "integrations"
    __table_args__ = (UniqueConstraint("workspace_id", "provider", name="uq_integrations_ws_provider"),)
    id: Mapped[int] = _pk()
    workspace_id: Mapped[int] = _ws()
    provider: Mapped[str] = mapped_column(String(40))
    category: Mapped[str] = mapped_column(String(20))
    enabled: Mapped[bool] = mapped_column(default=True)
    config: Mapped[dict[str, Any]] = mapped_column(default=dict)
    secrets_enc: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="untested")
    status_message: Mapped[str] = mapped_column(Text, default="")
    latency_ms: Mapped[int | None]
    last_checked_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = _created()


class Campaign(Base):
    __tablename__ = "campaigns"
    id: Mapped[int] = _pk()
    workspace_id: Mapped[int] = _ws()
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="")
    keywords: Mapped[list[str]] = mapped_column(default=list)
    regions: Mapped[list[str]] = mapped_column(default=list)
    languages: Mapped[list[str]] = mapped_column(default=list)
    budget: Mapped[float] = mapped_column(default=0.0)
    status: Mapped[str] = mapped_column(String(20), default="active")
    starts_on: Mapped[date | None]
    ends_on: Mapped[date | None]
    created_at: Mapped[datetime] = _created()


class Query(Base):
    __tablename__ = "queries"
    __table_args__ = (UniqueConstraint("workspace_id", "text", "region", "language", name="uq_queries_ws_text"),)
    id: Mapped[int] = _pk()
    workspace_id: Mapped[int] = _ws()
    campaign_id: Mapped[int | None] = mapped_column(ForeignKey("campaigns.id", ondelete="SET NULL"))
    text: Mapped[str] = mapped_column(String(200))
    region: Mapped[str] = mapped_column(String(4), default="")
    language: Mapped[str] = mapped_column(String(8), default="")
    source: Mapped[str] = mapped_column(String(20), default="preset")
    status: Mapped[str] = mapped_column(String(20), default="active", index=True)
    runs: Mapped[int] = mapped_column(default=0)
    found: Mapped[int] = mapped_column(default=0)
    approved: Mapped[int] = mapped_column(default=0)
    rejected: Mapped[int] = mapped_column(default=0)
    next_page_token: Mapped[str | None] = mapped_column(String(200))
    last_run_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = _created()


class Creator(Base):
    __tablename__ = "creators"
    __table_args__ = (
        UniqueConstraint("workspace_id", "platform", "platform_id", name="uq_creators_ws_platform"),
        Index("ix_creators_queue", "workspace_id", "status", "ai_score"),
    )
    id: Mapped[int] = _pk()
    workspace_id: Mapped[int] = _ws()
    platform: Mapped[str] = mapped_column(String(20), default="youtube")
    platform_id: Mapped[str] = mapped_column(String(120))
    handle: Mapped[str] = mapped_column(String(120), default="", index=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    url: Mapped[str] = mapped_column(String(400), default="")
    avatar_url: Mapped[str] = mapped_column(String(600), default="")
    country: Mapped[str] = mapped_column(String(4), default="")
    declared_language: Mapped[str] = mapped_column(String(12), default="")
    spoken_language: Mapped[str] = mapped_column(String(12), default="")
    spoken_confidence: Mapped[float] = mapped_column(default=0.0)
    # Reach
    subscribers: Mapped[int] = mapped_column(default=0)
    total_views: Mapped[int] = mapped_column(default=0)
    video_count: Mapped[int] = mapped_column(default=0)
    avg_views: Mapped[float] = mapped_column(default=0.0)
    avg_likes: Mapped[float] = mapped_column(default=0.0)
    avg_comments: Mapped[float] = mapped_column(default=0.0)
    engagement_rate: Mapped[float] = mapped_column(default=0.0)
    view_sub_ratio: Mapped[float] = mapped_column(default=0.0)
    shorts_ratio: Mapped[float] = mapped_column(default=0.0)
    uploads_per_week: Mapped[float] = mapped_column(default=0.0)
    last_upload_at: Mapped[datetime | None]
    # Trust
    integrity_badge: Mapped[str] = mapped_column(String(20), default="needs_review")
    integrity_score: Mapped[int] = mapped_column(default=50)
    integrity_notes: Mapped[list[str]] = mapped_column(default=list)
    avatar_hash: Mapped[str] = mapped_column(String(32), default="")
    brand_safety: Mapped[list[str]] = mapped_column(default=list)
    # Contact
    email: Mapped[str] = mapped_column(String(200), default="", index=True)
    emails: Mapped[list[str]] = mapped_column(default=list)
    discord: Mapped[str] = mapped_column(String(200), default="")
    twitter: Mapped[str] = mapped_column(String(120), default="")
    instagram: Mapped[str] = mapped_column(String(120), default="")
    links: Mapped[list[str]] = mapped_column(default=list)
    # Provenance
    query_id: Mapped[int | None] = mapped_column(ForeignKey("queries.id", ondelete="SET NULL"), index=True)
    campaign_id: Mapped[int | None] = mapped_column(ForeignKey("campaigns.id", ondelete="SET NULL"))
    competitor_id: Mapped[int | None] = mapped_column(ForeignKey("competitors.id", ondelete="SET NULL"))
    source_type: Mapped[str] = mapped_column(String(30), default="search")
    person_key: Mapped[str] = mapped_column(String(64), default="", index=True)
    # Evaluation
    ai_score: Mapped[int] = mapped_column(default=0)
    promo_score: Mapped[int] = mapped_column(default=0)
    committee: Mapped[dict[str, Any]] = mapped_column(default=dict)
    speech: Mapped[dict[str, Any]] = mapped_column(default=dict)
    pitch_hook: Mapped[str] = mapped_column(Text, default="")
    recommended_format: Mapped[str] = mapped_column(String(20), default="")
    cpm_low: Mapped[float] = mapped_column(default=0.0)
    cpm_high: Mapped[float] = mapped_column(default=0.0)
    # Workflow
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    stage: Mapped[str] = mapped_column(String(20), default="")
    filtered_reason: Mapped[str] = mapped_column(Text, default="")
    filtered_rule_id: Mapped[int | None]
    reviewed_at: Mapped[datetime | None]
    reviewed_by: Mapped[int | None]
    snoozed_until: Mapped[datetime | None]  # out of the queue until then
    found_at: Mapped[datetime] = _created()

    videos: Mapped[list[CreatorVideo]] = relationship(
        back_populates="creator", cascade="all, delete-orphan", order_by="CreatorVideo.published_at.desc()"
    )
    query: Mapped[Query | None] = relationship()


# Outreach needs a creator row to write to. An approved place or business gets one with this platform,
# which every creator list and statistic leaves out.
CONTACT_PLATFORM = "entity"
IS_CREATOR = Creator.platform != CONTACT_PLATFORM


class CreatorVideo(Base):
    __tablename__ = "creator_videos"
    __table_args__ = (UniqueConstraint("creator_id", "video_id", name="uq_creator_videos_video"),)
    id: Mapped[int] = _pk()
    creator_id: Mapped[int] = mapped_column(ForeignKey("creators.id", ondelete="CASCADE"), index=True)
    video_id: Mapped[str] = mapped_column(String(60), index=True)
    title: Mapped[str] = mapped_column(String(300))
    description: Mapped[str] = mapped_column(Text, default="")
    published_at: Mapped[datetime | None]
    duration_seconds: Mapped[int] = mapped_column(default=0)
    is_short: Mapped[bool] = mapped_column(default=False)
    views: Mapped[int] = mapped_column(default=0)
    likes: Mapped[int] = mapped_column(default=0)
    comments: Mapped[int] = mapped_column(default=0)
    thumbnail_url: Mapped[str] = mapped_column(String(600), default="")
    transcript_language: Mapped[str] = mapped_column(String(12), default="")
    transcript_excerpt: Mapped[str] = mapped_column(Text, default="")

    creator: Mapped[Creator] = relationship(back_populates="videos")


class CreatorLink(Base):
    """Edges of the creator network graph (featured channels, collab mentions, same person)."""

    __tablename__ = "creator_links"
    __table_args__ = (UniqueConstraint("source_id", "target_ref", "kind", name="uq_creator_links_edge"),)
    id: Mapped[int] = _pk()
    workspace_id: Mapped[int] = _ws()
    source_id: Mapped[int] = mapped_column(ForeignKey("creators.id", ondelete="CASCADE"), index=True)
    target_id: Mapped[int | None] = mapped_column(ForeignKey("creators.id", ondelete="CASCADE"), index=True)
    target_ref: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(20))
    crawled: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = _created()


class BrowserSession(Base):
    __tablename__ = "browser_sessions"
    id: Mapped[int] = _pk()
    workspace_id: Mapped[int] = _ws()
    creator_id: Mapped[int | None] = mapped_column(ForeignKey("creators.id", ondelete="CASCADE"), index=True)
    entity_id: Mapped[int | None] = mapped_column(ForeignKey("entities.id", ondelete="CASCADE"), index=True)
    start_url: Mapped[str] = mapped_column(String(600))
    current_url: Mapped[str] = mapped_column(String(600), default="")
    status: Mapped[str] = mapped_column(String(20), default="starting")
    steps: Mapped[list[Any]] = mapped_column(default=list)
    findings: Mapped[dict[str, Any]] = mapped_column(default=dict)
    error: Mapped[str] = mapped_column(Text, default="")
    started_at: Mapped[datetime] = _created()
    ended_at: Mapped[datetime | None]


class FeedbackEvent(Base):
    __tablename__ = "feedback_events"
    id: Mapped[int] = _pk()
    workspace_id: Mapped[int] = _ws()
    creator_id: Mapped[int] = mapped_column(ForeignKey("creators.id", ondelete="CASCADE"), index=True)
    query_id: Mapped[int | None] = mapped_column(ForeignKey("queries.id", ondelete="SET NULL"))
    user_id: Mapped[int | None]
    action: Mapped[str] = mapped_column(String(20), index=True)
    score: Mapped[int] = mapped_column(default=0)
    reason_code: Mapped[str] = mapped_column(String(40), default="")
    note: Mapped[str] = mapped_column(Text, default="")
    ai_score: Mapped[int] = mapped_column(default=0)
    undone: Mapped[bool] = mapped_column(default=False)
    before: Mapped[str | None] = mapped_column(String(20))  # the status it changed
    replaced_id: Mapped[int | None]  # the decision it took the place of
    created_at: Mapped[datetime] = _created()


class AIFeedbackRule(Base):
    __tablename__ = "ai_feedback_rules"
    __table_args__ = (Index("ix_ai_feedback_rules_lookup", "workspace_id", "kind", "status"),)
    id: Mapped[int] = _pk()
    workspace_id: Mapped[int] = _ws()
    # penalty = one rejection's metadata; filter = hard negative; guidance = prompt instruction;
    # trait = positive signal learned from promo results
    kind: Mapped[str] = mapped_column(String(20))
    field: Mapped[str] = mapped_column(String(30), default="text")
    operator: Mapped[str] = mapped_column(String(10), default="contains")
    pattern: Mapped[str] = mapped_column(String(300), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    reason_code: Mapped[str] = mapped_column(String(40), default="")
    status: Mapped[str] = mapped_column(String(20), default="active")
    source: Mapped[str] = mapped_column(String(20), default="manual")
    evidence_count: Mapped[int] = mapped_column(default=1)
    hits: Mapped[int] = mapped_column(default=0)
    creator_id: Mapped[int | None] = mapped_column(ForeignKey("creators.id", ondelete="SET NULL"))
    feedback_id: Mapped[int | None] = mapped_column(ForeignKey("feedback_events.id", ondelete="CASCADE"))
    meta: Mapped[dict[str, Any]] = mapped_column(default=dict)
    entity_type: Mapped[str] = mapped_column(String(20), default="creator", server_default="creator")
    entity_id: Mapped[int | None] = mapped_column(ForeignKey("entities.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = _created()


class QuotaUsage(Base):
    __tablename__ = "quota_usage"
    __table_args__ = (UniqueConstraint("workspace_id", "day", "bucket", name="uq_quota_usage_day"),)
    id: Mapped[int] = _pk()
    workspace_id: Mapped[int] = _ws()
    day: Mapped[date]
    bucket: Mapped[str] = mapped_column(String(20))
    used: Mapped[int] = mapped_column(default=0)
    exhausted_at: Mapped[datetime | None]
    warned: Mapped[bool] = mapped_column(default=False)


class ActivityLog(Base):
    __tablename__ = "activity_logs"
    id: Mapped[int] = _pk()
    workspace_id: Mapped[int] = _ws()
    kind: Mapped[str] = mapped_column(String(40))
    level: Mapped[str] = mapped_column(String(10), default="info")
    message: Mapped[str] = mapped_column(Text)
    data: Mapped[dict[str, Any]] = mapped_column(default=dict)
    created_at: Mapped[datetime] = _created()


class Competitor(Base):
    __tablename__ = "competitors"
    id: Mapped[int] = _pk()
    workspace_id: Mapped[int] = _ws()
    name: Mapped[str] = mapped_column(String(120))
    domains: Mapped[list[str]] = mapped_column(default=list)
    keywords: Mapped[list[str]] = mapped_column(default=list)
    notes: Mapped[str] = mapped_column(Text, default="")
    active: Mapped[bool] = mapped_column(default=True)
    last_scanned_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = _created()


class PitchTemplate(Base):
    __tablename__ = "pitch_templates"
    id: Mapped[int] = _pk()
    workspace_id: Mapped[int] = _ws()
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(20), default="initial")
    subject: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(default=True)
    sends: Mapped[int] = mapped_column(default=0)
    replies: Mapped[int] = mapped_column(default=0)
    positives: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime] = _created()


class OutreachMessage(Base):
    __tablename__ = "outreach_messages"
    __table_args__ = (
        Index("ix_outreach_due", "status", "scheduled_at"),
        UniqueConstraint("workspace_id", "provider_message_id", name="uq_outreach_provider_message"),
    )
    id: Mapped[int] = _pk()
    workspace_id: Mapped[int] = _ws()
    creator_id: Mapped[int] = mapped_column(ForeignKey("creators.id", ondelete="CASCADE"), index=True)
    template_id: Mapped[int | None] = mapped_column(ForeignKey("pitch_templates.id", ondelete="SET NULL"))
    direction: Mapped[str] = mapped_column(String(10), default="out")
    step: Mapped[int] = mapped_column(default=0)
    to_email: Mapped[str] = mapped_column(String(200), default="")
    from_email: Mapped[str] = mapped_column(String(200), default="")
    subject: Mapped[str] = mapped_column(String(300), default="")
    body: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="draft")
    scheduled_at: Mapped[datetime | None]
    sent_at: Mapped[datetime | None]
    approved_by: Mapped[int | None]
    approved_at: Mapped[datetime | None]
    dry_run: Mapped[bool] = mapped_column(default=False)
    provider: Mapped[str] = mapped_column(String(40), default="")
    provider_message_id: Mapped[str | None] = mapped_column(String(300))
    thread_ref: Mapped[str] = mapped_column(String(300), default="")
    classification: Mapped[str] = mapped_column(String(20), default="")
    classification_confidence: Mapped[float] = mapped_column(default=0.0)
    quoted_price: Mapped[float | None]
    quoted_currency: Mapped[str] = mapped_column(String(3), default="")
    error: Mapped[str] = mapped_column(Text, default="")
    attempts: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime] = _created()

    creator: Mapped[Creator] = relationship()


class LaunchWave(Base):
    __tablename__ = "launch_waves"
    id: Mapped[int] = _pk()
    workspace_id: Mapped[int] = _ws()
    name: Mapped[str] = mapped_column(String(120))
    drop_at: Mapped[datetime]
    stagger_minutes: Mapped[int] = mapped_column(default=0)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = _created()


class PromoCampaign(Base):
    __tablename__ = "promo_campaigns"
    __table_args__ = (UniqueConstraint("workspace_id", "tracking_code", name="uq_promo_campaigns_code"),)
    id: Mapped[int] = _pk()
    workspace_id: Mapped[int] = _ws()
    creator_id: Mapped[int] = mapped_column(ForeignKey("creators.id", ondelete="CASCADE"), index=True)
    campaign_id: Mapped[int | None] = mapped_column(ForeignKey("campaigns.id", ondelete="SET NULL"))
    wave_id: Mapped[int | None] = mapped_column(ForeignKey("launch_waves.id", ondelete="SET NULL"), index=True)
    format: Mapped[str] = mapped_column(String(20), default="integration")
    price: Mapped[float] = mapped_column(default=0.0)
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    tracking_code: Mapped[str] = mapped_column(String(60))
    tracking_url: Mapped[str] = mapped_column(String(400), default="")
    drop_at: Mapped[datetime | None]
    video_id: Mapped[str] = mapped_column(String(60), default="")
    video_url: Mapped[str] = mapped_column(String(400), default="")
    live_at: Mapped[datetime | None]
    status: Mapped[str] = mapped_column(String(20), default="booked")
    guard_status: Mapped[str] = mapped_column(String(20), default="waiting")
    brief: Mapped[dict[str, Any]] = mapped_column(default=dict)
    share_token: Mapped[str] = mapped_column(String(48), unique=True)
    created_at: Mapped[datetime] = _created()

    creator: Mapped[Creator] = relationship()
    snapshots: Mapped[list[PromoSnapshot]] = relationship(
        back_populates="promo", cascade="all, delete-orphan", order_by="PromoSnapshot.due_at"
    )


class PromoSnapshot(Base):
    __tablename__ = "promo_snapshots"
    __table_args__ = (UniqueConstraint("promo_id", "label", name="uq_promo_snapshots_label"),)
    id: Mapped[int] = _pk()
    promo_id: Mapped[int] = mapped_column(ForeignKey("promo_campaigns.id", ondelete="CASCADE"), index=True)
    label: Mapped[str] = mapped_column(String(10))
    due_at: Mapped[datetime] = mapped_column(index=True)
    taken_at: Mapped[datetime | None]
    status: Mapped[str] = mapped_column(String(20), default="pending")
    link_present: Mapped[bool | None]
    views: Mapped[int] = mapped_column(default=0)
    likes: Mapped[int] = mapped_column(default=0)
    comments: Mapped[int] = mapped_column(default=0)
    detail: Mapped[str] = mapped_column(Text, default="")

    promo: Mapped[PromoCampaign] = relationship(back_populates="snapshots")


class TelemetryEvent(Base):
    __tablename__ = "telemetry_events"
    __table_args__ = (
        UniqueConstraint("workspace_id", "event_id", name="uq_telemetry_events_event"),
        Index("ix_telemetry_rollup", "workspace_id", "promo_id", "event_type"),
    )
    id: Mapped[int] = _pk()
    workspace_id: Mapped[int] = _ws()
    promo_id: Mapped[int | None] = mapped_column(ForeignKey("promo_campaigns.id", ondelete="SET NULL"))
    tracking_code: Mapped[str] = mapped_column(String(60), index=True)
    event_type: Mapped[str] = mapped_column(String(20))
    event_id: Mapped[str] = mapped_column(String(80))
    user_hash: Mapped[str] = mapped_column(String(64), default="")
    value: Mapped[float] = mapped_column(default=0.0)
    currency: Mapped[str] = mapped_column(String(3), default="")
    occurred_at: Mapped[datetime]
    created_at: Mapped[datetime] = _created()


class DNCEntry(Base):
    __tablename__ = "dnc_list"
    __table_args__ = (UniqueConstraint("workspace_id", "value", name="uq_dnc_list_value"),)
    id: Mapped[int] = _pk()
    workspace_id: Mapped[int] = _ws()
    value: Mapped[str] = mapped_column(String(200))  # address, or @domain
    reason: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[datetime] = _created()


class FraudEntry(Base):
    __tablename__ = "fraud_blacklist"
    __table_args__ = (UniqueConstraint("workspace_id", "kind", "value", name="uq_fraud_blacklist_value"),)
    id: Mapped[int] = _pk()
    workspace_id: Mapped[int] = _ws()
    kind: Mapped[str] = mapped_column(String(20))
    value: Mapped[str] = mapped_column(String(200))
    reason: Mapped[str] = mapped_column(String(300), default="")
    creator_id: Mapped[int | None] = mapped_column(ForeignKey("creators.id", ondelete="SET NULL"))
    entity_id: Mapped[int | None] = mapped_column(ForeignKey("entities.id", ondelete="SET NULL"), index=True)
    created_at: Mapped[datetime] = _created()


class Entity(Base):
    """Anything a finder can discover, except creators, which keep their own richer table.

    The read-only `directory` view (see `entities/directory.py`) lists both together.
    """

    __tablename__ = "entities"
    __table_args__ = (
        UniqueConstraint("workspace_id", "entity_type", "source_plugin", "external_id", name="uq_entities_source"),
        Index("ix_entities_queue", "workspace_id", "entity_type", "status", "ai_score"),
        Index("ix_entities_geo", "workspace_id", "lat", "lng"),
        Index("ix_entities_fingerprint", "workspace_id", "entity_type", "fingerprint"),
    )
    id: Mapped[int] = _pk()
    workspace_id: Mapped[int] = _ws()
    entity_type: Mapped[str] = mapped_column(String(20))
    external_id: Mapped[str] = mapped_column(String(200))
    title: Mapped[str] = mapped_column(String(300))
    subtitle: Mapped[str] = mapped_column(String(300), default="")
    url: Mapped[str] = mapped_column(String(600), default="")
    lat: Mapped[float | None]
    lng: Mapped[float | None]
    city: Mapped[str] = mapped_column(String(120), default="")
    country: Mapped[str] = mapped_column(String(4), default="")
    contacts_json: Mapped[dict[str, Any]] = mapped_column(default=dict)  # email, phone, discord, socials
    attributes_json: Mapped[dict[str, Any]] = mapped_column(default=dict)  # whatever the plugin declares
    ai_score: Mapped[int] = mapped_column(default=0)
    ai_reason: Mapped[str] = mapped_column(Text, default="")
    scored_by: Mapped[str] = mapped_column(String(80), default="rules")
    score_parts: Mapped[list[Any] | None]  # what the points are made of, if rules gave them
    source_plugin: Mapped[str] = mapped_column(String(60))
    status: Mapped[str] = mapped_column(String(20), default="pending")
    filtered_reason: Mapped[str] = mapped_column(Text, default="")
    filtered_rule_id: Mapped[int | None]
    fingerprint: Mapped[str] = mapped_column(String(40), default="")
    run_id: Mapped[int | None] = mapped_column(index=True)
    contact_id: Mapped[int | None] = mapped_column(ForeignKey("creators.id", ondelete="SET NULL"))
    reviewed_at: Mapped[datetime | None]
    reviewed_by: Mapped[int | None]
    snoozed_until: Mapped[datetime | None]
    discovered_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class EntityFeedback(Base):
    __tablename__ = "entity_feedback"
    id: Mapped[int] = _pk()
    workspace_id: Mapped[int] = _ws()
    entity_id: Mapped[int] = mapped_column(ForeignKey("entities.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int | None]
    action: Mapped[str] = mapped_column(String(20))
    score: Mapped[int] = mapped_column(default=0)
    reason_code: Mapped[str] = mapped_column(String(40), default="")
    note: Mapped[str] = mapped_column(Text, default="")
    ai_score: Mapped[int] = mapped_column(default=0)
    undone: Mapped[bool] = mapped_column(default=False)
    before: Mapped[str | None] = mapped_column(String(20))  # the status it changed
    replaced_id: Mapped[int | None]  # the decision it took the place of
    created_at: Mapped[datetime] = _created()


ONE_LEAD = "(creator_id IS NULL) <> (entity_id IS NULL)"


class LeadNote(Base):
    """Plain text about one creator or one entity. `version` lets two people edit without losing either's words."""

    __tablename__ = "lead_notes"
    __table_args__ = (
        CheckConstraint(ONE_LEAD, name="ck_lead_notes_one_lead"),
        Index("ix_lead_notes_ws_creator", "workspace_id", "creator_id", "pinned", "updated_at"),
        Index("ix_lead_notes_ws_entity", "workspace_id", "entity_id", "pinned", "updated_at"),
        {"sqlite_autoincrement": True},
    )
    id: Mapped[int] = _pk()
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    creator_id: Mapped[int | None] = mapped_column(ForeignKey("creators.id", ondelete="CASCADE"))
    entity_id: Mapped[int | None] = mapped_column(ForeignKey("entities.id", ondelete="CASCADE"))
    author_user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    author_name: Mapped[str] = mapped_column(String(80), default="")
    body: Mapped[str] = mapped_column(Text, default="")
    pinned: Mapped[bool] = mapped_column(default=False)
    version: Mapped[int] = mapped_column(default=1)
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)


class Tag(Base):
    __tablename__ = "tags"
    __table_args__ = (UniqueConstraint("workspace_id", "slug", name="uq_tags_slug"),)
    id: Mapped[int] = _pk()
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(40))
    slug: Mapped[str] = mapped_column(String(48))
    tone: Mapped[str] = mapped_column(String(10), default="neutral")
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class EntityTag(Base):
    """One tag on one creator or entity."""

    __tablename__ = "entity_tags"
    __table_args__ = (
        CheckConstraint(ONE_LEAD, name="ck_entity_tags_one_lead"),
        UniqueConstraint("tag_id", "creator_id", name="uq_entity_tags_creator"),
        UniqueConstraint("tag_id", "entity_id", name="uq_entity_tags_entity"),
    )
    id: Mapped[int] = _pk()
    tag_id: Mapped[int] = mapped_column(ForeignKey("tags.id", ondelete="CASCADE"))
    creator_id: Mapped[int | None] = mapped_column(ForeignKey("creators.id", ondelete="CASCADE"), index=True)
    entity_id: Mapped[int | None] = mapped_column(ForeignKey("entities.id", ondelete="CASCADE"), index=True)


class DuplicateDismissal(Base):
    """Two rows a person has said are not the same. The smaller id comes first."""

    __tablename__ = "duplicate_dismissals"
    __table_args__ = (
        UniqueConstraint("workspace_id", "kind", "first_id", "second_id", name="uq_duplicate_dismissals_pair"),
    )
    id: Mapped[int] = _pk()
    workspace_id: Mapped[int] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(10))  # creator or entity
    first_id: Mapped[int]
    second_id: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


class InstalledPlugin(Base):
    """A plugin added by an admin. Built-in ones are found on disk and have no row here."""

    __tablename__ = "plugins"
    id: Mapped[str] = mapped_column(String(60), primary_key=True)
    version: Mapped[str] = mapped_column(String(40))
    source: Mapped[str] = mapped_column(String(400), default="")
    checksum: Mapped[str] = mapped_column(String(64), default="")
    permissions: Mapped[list[str]] = mapped_column(default=list)  # what the admin agreed to
    installed_by: Mapped[int | None]
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)


class PluginSetting(Base):
    """One workspace's switch and settings for one plugin."""

    __tablename__ = "plugin_settings"
    __table_args__ = (UniqueConstraint("workspace_id", "plugin_id", name="uq_plugin_settings_plugin"),)
    id: Mapped[int] = _pk()
    workspace_id: Mapped[int] = _ws()
    plugin_id: Mapped[str] = mapped_column(String(60))
    enabled: Mapped[bool] = mapped_column(default=True)
    config: Mapped[dict[str, Any]] = mapped_column(default=dict)
    secrets_enc: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="untested")
    status_message: Mapped[str] = mapped_column(Text, default="")
    latency_ms: Mapped[int | None]
    last_checked_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = _created()


class PluginRun(Base):
    __tablename__ = "plugin_runs"
    id: Mapped[int] = _pk()
    workspace_id: Mapped[int] = _ws()
    plugin_id: Mapped[str] = mapped_column(String(60), index=True)
    trigger: Mapped[str] = mapped_column(String(20), default="manual")  # manual, map, agent or mcp
    input: Mapped[dict[str, Any]] = mapped_column(default=dict)
    goal: Mapped[str] = mapped_column(String(300), default="")
    status: Mapped[str] = mapped_column(String(20), default="queued")
    message: Mapped[str] = mapped_column(Text, default="")
    found: Mapped[int] = mapped_column(default=0)
    queued: Mapped[int] = mapped_column(default=0)
    filtered: Mapped[int] = mapped_column(default=0)
    duplicates: Mapped[int] = mapped_column(default=0)
    user_id: Mapped[int | None]
    created_at: Mapped[datetime] = _created()
    ended_at: Mapped[datetime | None]


class MCPServer(Base):
    """An external MCP server whose tools ScoutOS may call."""

    __tablename__ = "mcp_servers"
    __table_args__ = (UniqueConstraint("workspace_id", "name", name="uq_mcp_servers_name"),)
    id: Mapped[int] = _pk()
    workspace_id: Mapped[int] = _ws()
    name: Mapped[str] = mapped_column(String(60))
    url: Mapped[str] = mapped_column(String(400))
    secrets_enc: Mapped[str | None] = mapped_column(Text)
    enabled: Mapped[bool] = mapped_column(default=True)
    tools: Mapped[list[Any]] = mapped_column(default=list)  # as listed at the last test
    allowed_tools: Mapped[list[str]] = mapped_column(default=list)
    status: Mapped[str] = mapped_column(String(20), default="untested")
    status_message: Mapped[str] = mapped_column(Text, default="")
    latency_ms: Mapped[int | None]
    last_checked_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = _created()


class MCPToken(Base):
    """Lets an outside AI agent use this workspace's finders. Only a hash is kept."""

    __tablename__ = "mcp_tokens"
    id: Mapped[int] = _pk()
    workspace_id: Mapped[int] = _ws()
    name: Mapped[str] = mapped_column(String(60))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    hint: Mapped[str] = mapped_column(String(8), default="")
    can_run: Mapped[bool] = mapped_column(default=True)
    can_act: Mapped[bool] = mapped_column(default=False)
    created_by: Mapped[int | None]
    last_used_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = _created()


class SystemState(Base):
    """Small key/value store for scheduler timestamps and engine state."""

    __tablename__ = "system_state"
    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    value: Mapped[dict[str, Any]] = mapped_column(default=dict)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow)
