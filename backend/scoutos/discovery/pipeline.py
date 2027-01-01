"""Search → enrich → evaluate → store, for one query or one list of channels."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..agents.committee import run_committee
from ..agents.schemas import Adjustment, Candidate, Committee
from ..agents.transcripts import TranscriptsBlocked, analyze
from ..agents.vision import thumbnails
from ..context import AppContext
from ..core.activity import record
from ..core.clock import utcnow
from ..core.events import emit
from ..core.images import dhash, fetch_image
from ..db.models import AIFeedbackRule, Creator, CreatorLink, CreatorVideo, Query, Workspace
from ..learning import fewshot, rules
from ..outreach.pricing import estimate_price
from ..youtube.contacts import parse_contacts
from . import competitors, fraud, integrity
from .metrics import compute_metrics
from .source import ChannelData, DiscoverySource, VideoData

log = logging.getLogger(__name__)
VIDEOS_PER_CHANNEL = 15
DEFAULT_MIN_QUEUE_SCORE = 40


@dataclass
class CycleResult:
    query: str = ""
    seen: int = 0
    new: int = 0
    skipped: int = 0
    filtered: int = 0
    queued: int = 0
    stopped: bool = False


class Pipeline:
    def __init__(
        self,
        ctx: AppContext,
        workspace: Workspace,
        source: DiscoverySource,
        should_stop: Callable[[], bool] = lambda: False,
    ) -> None:
        self.ctx, self.workspace, self.source, self.should_stop = ctx, workspace, source, should_stop
        self.llm = ctx.llm(workspace)
        self.transcripts = ctx.transcripts(workspace)
        self._warned: set[str] = set()
        with ctx.db.session() as s:
            self.rivals = competitors.active(s, workspace.id)

    # Stages --------------------------------------------------------------------

    def say(self, kind: str, message: str, level: str = "info", **data: Any) -> None:
        with self.ctx.db.session() as s:
            record(s, self.workspace.id, kind, message, level, **data)

    def warn_once(self, topic: str, message: str) -> None:
        if topic not in self._warned:
            self._warned.add(topic)
            self.say("engine", message, "warning")

    def run_query(self, query: Query) -> CycleResult:
        where = f" in {query.region}" if query.region else ""
        self.say("search", f"Searching YouTube for \u201c{query.text}\u201d{where}", query_id=query.id)
        page = self.source.search(query.text, query.region, query.language, query.next_page_token)
        with self.ctx.db.session() as s:
            row = s.get(Query, query.id)
            if row:
                row.runs += 1
                row.last_run_at = utcnow()
                row.next_page_token = page.next_page_token
        result = self.evaluate_ids(page.channel_ids, query=query)
        result.query = query.text
        with self.ctx.db.session() as s:
            row = s.get(Query, query.id)
            if row:
                row.found += result.queued
        return result

    def unknown_ids(self, ids: list[str], platform: str = "youtube") -> list[str]:
        with self.ctx.db.session() as s:
            known = set(
                s.scalars(
                    select(Creator.platform_id).where(
                        Creator.workspace_id == self.workspace.id,
                        Creator.platform == platform,
                        Creator.platform_id.in_(ids),
                    )
                )
            )
        return [i for i in dict.fromkeys(ids) if i not in known]

    def evaluate_ids(self, ids: list[str], query: Query | None = None, source_type: str = "search") -> CycleResult:
        fresh = self.unknown_ids(ids)
        channels = self.source.channels(fresh) if fresh else []
        result = self.evaluate(channels, query=query, source_type=source_type)
        result.seen = len(ids)
        return result

    def in_range(self, channel: ChannelData) -> bool:
        w = self.workspace
        if channel.platform != "youtube" and not channel.subscribers:
            return True  # some platforms do not publish follower counts
        return w.min_subscribers <= channel.subscribers <= w.max_subscribers

    def evaluate(
        self, channels: list[ChannelData], query: Query | None = None, source_type: str = "search"
    ) -> CycleResult:
        result = CycleResult(seen=len(channels), new=len(channels))
        sized = [c for c in channels if self.in_range(c)]
        result.skipped = len(channels) - len(sized)
        if channels:
            self.say(
                "filter",
                f"{len(channels)} new channels, {len(sized)} within "
                f"{self.workspace.min_subscribers:,} to {self.workspace.max_subscribers:,} subscribers",
            )
        videos = self.source.recent_videos(sized, VIDEOS_PER_CHANNEL) if sized else {}
        return self.evaluate_all(sized, videos, result, query, source_type)

    def evaluate_all(
        self,
        channels: list[ChannelData],
        videos: dict[str, list[VideoData]],
        result: CycleResult,
        query: Query | None,
        source_type: str,
    ) -> CycleResult:
        for channel in channels:
            if self.should_stop():
                result.stopped = True
                break
            outcome = self.evaluate_one(channel, videos.get(channel.platform_id, []), query, source_type)
            if outcome == "queued":
                result.queued += 1
            elif outcome == "filtered":
                result.filtered += 1
            else:
                result.skipped += 1
        return result

    def evaluate_one(self, channel: ChannelData, videos: list[VideoData], query: Query | None, source_type: str) -> str:
        metrics = compute_metrics(channel, videos)
        if channel.platform == "youtube" and metrics.avg_views < self.workspace.min_avg_views:
            return "skipped"  # live platforms report concurrent viewers, a different scale
        contacts = parse_contacts(channel.description, "\n".join(channel.links), *(v.description for v in videos[:5]))
        candidate = Candidate(channel, videos, metrics, contacts)
        avatar = fetch_image(self.ctx.http, channel.avatar_url) if channel.avatar_url else None
        avatar_hash = dhash(avatar) if avatar else ""
        if blocked := self.apply_filters(candidate, query, source_type, avatar_hash):
            return blocked
        candidate.speech = self.listen(candidate)
        if candidate.speech and (blocked := self.apply_filters(candidate, query, source_type)):
            return blocked
        candidate.comments = self.sample_comments(candidate)
        candidate.integrity = integrity.audit(candidate, self.workspace.target_languages)
        extra: dict[str, Any] = {"avatar_hash": avatar_hash}
        rival = competitors.match(self.rivals, channel, videos)
        if rival:
            candidate.competitor = rival[0].name
            extra["competitor_id"] = rival[0].id
            source_type = "competitor_match"
            self.say("competitor", f"{channel.title} has promoted {rival[0].name} in {rival[1]}")
        elif source_type == "competitor_scan":
            source_type = "search"  # found while looking for a rival, but with no evidence of a promotion
        committee = self.deliberate(candidate)
        self.take_points(candidate, committee)
        if rival:
            committee.closer.promo_score = min(100, committee.closer.promo_score + competitors.PROMO_BOOST)
        return self.store(candidate, committee, query, source_type, extra)

    def apply_filters(
        self, candidate: Candidate, query: Query | None, source_type: str, avatar_hash: str = ""
    ) -> str | None:
        """Hard negatives are checked before any transcript or AI cost."""
        facts = rules.Facts.of(candidate)
        profile = Profile(candidate.channel.handle, **{f: getattr(candidate.contacts, f) for f in CONTACT_FIELDS})
        twin = None
        with self.ctx.db.session() as s:
            banned = fraud.match(s, self.workspace.id, fraud.fingerprints(profile, avatar_hash))
            if banned is None:
                twin = fraud.same_person(s, self.workspace.id, profile, candidate.channel.platform)
        if banned:
            reason = f"Matches a blacklisted {banned.kind}" + (f": {banned.reason}" if banned.reason else "")
            return self.store_filtered(candidate, query, source_type, reason)
        if twin and twin.status in ("pending", "approved"):
            where = twin.platform.capitalize().replace("Youtube", "YouTube")
            reason = f"Same person as {twin.title} on {where}, who is already in your pipeline"
            return self.store_filtered(candidate, query, source_type, reason, twin=twin)
        with self.ctx.db.session() as s:
            rule = rules.first_match(rules.active_filters(s, self.workspace.id), facts)
        if rule:
            return self.store_filtered(candidate, query, source_type, rule.description, rule)
        term = next((k for k in self.workspace.exclude_keywords if rules.contains(facts.text, k)), None)
        if term:
            return self.store_filtered(
                candidate, query, source_type, f"Mentions the excluded phrase \u201c{term}\u201d"
            )
        return None

    def take_points(self, candidate: Candidate, committee: Committee) -> None:
        """Rules that lower a score instead of hiding the find."""
        facts = rules.Facts.of(candidate)
        with self.ctx.db.session() as s:
            for rule in rules.active(s, self.workspace.id, "creator"):
                if rules.is_soft(rule) and rules.matches(rule, facts):
                    points = min(rules.soft_points(rule), committee.closer.ai_score)
                    committee.closer.ai_score -= points
                    committee.adjustments.append(Adjustment(rule=rule.description, points=-points))
                    rule.hits += 1

    def sample_comments(self, candidate: Candidate) -> list[str]:
        """Top comments of the most-watched recent video. One quota unit."""
        videos = [v for v in candidate.videos[:10] if v.comments]
        if candidate.channel.platform != "youtube" or not videos:
            return []
        return self.source.top_comments(max(videos, key=lambda v: v.views).video_id)[:50]

    def listen(self, candidate: Candidate) -> dict[str, Any]:
        if candidate.channel.platform != "youtube":
            return {}
        try:
            speech = analyze(candidate.videos, self.transcripts)
        except TranscriptsBlocked as exc:
            self.warn_once("transcripts", f"{exc}. Using declared languages until it recovers.")
            return {}
        if speech:
            self.say(
                "transcript",
                f"Listened to {speech['samples']} videos by {candidate.channel.title}: "
                f"{speech['language']}, {speech['confidence']:.0%} confident",
            )
        return speech

    def deliberate(self, candidate: Candidate) -> Committee:
        examples, guidance = {}, []
        if self.llm:
            with self.ctx.db.session() as s:
                examples = fewshot.build_examples(s, self.workspace.id, rules.Facts.of(candidate))
                guidance = rules.guidance(s, self.workspace.id)
        images = []
        if self.llm and self.ctx.flag(self.workspace, "vision_scoring_enabled"):
            images = thumbnails(self.ctx.http, candidate.videos)
        committee, problem = run_committee(self.llm, candidate, self.workspace, examples, guidance, images)
        if problem:
            self.warn_once("llm", f"AI scoring failed, so rules scored this batch. {problem}")
        return committee

    # Persistence ---------------------------------------------------------------

    def link_person(self, s: Session, creator: Creator, twin: Creator) -> None:
        """Give both profiles one person key, so nobody is pitched twice."""
        twin = s.get_one(Creator, twin.id)
        twin.person_key = twin.person_key or fraud.new_person_key()
        creator.person_key = twin.person_key
        s.add(
            CreatorLink(
                workspace_id=self.workspace.id,
                source_id=twin.id,
                target_id=creator.id,
                target_ref=creator.platform_id,
                kind="same_person",
            )
        )

    def store_filtered(
        self,
        candidate: Candidate,
        query: Query | None,
        source_type: str,
        reason: str,
        rule: AIFeedbackRule | None = None,
        twin: Creator | None = None,
    ) -> str:
        channel = candidate.channel
        with self.ctx.db.session() as s:
            creator = Creator(
                workspace_id=self.workspace.id,
                platform=channel.platform,
                platform_id=channel.platform_id,
                handle=channel.handle,
                title=channel.title,
                url=channel.url,
                country=channel.country,
                subscribers=channel.subscribers,
                avg_views=candidate.metrics.avg_views,
                shorts_ratio=candidate.metrics.shorts_ratio,
                spoken_language=candidate.language,
                query_id=query.id if query else None,
                source_type=source_type,
                status="filtered",
                filtered_reason=reason,
                filtered_rule_id=rule.id if rule else None,
            )
            s.add(creator)
            s.flush()
            if twin:
                self.link_person(s, creator, twin)
            if rule and (row := s.get(AIFeedbackRule, rule.id)):
                row.hits += 1
            record(s, self.workspace.id, "avoided", f"Avoided {channel.title}. {reason}")
        return "filtered"

    def store(
        self,
        candidate: Candidate,
        committee: Committee,
        query: Query | None,
        source_type: str,
        extra: dict[str, Any] | None = None,
    ) -> str:
        channel, metrics, contacts = candidate.channel, candidate.metrics, candidate.contacts
        closer = committee.closer
        base = self.workspace.settings.get("cpm_base")
        price = estimate_price(
            preset=self.workspace.preset,
            fmt=closer.recommended_format,
            avg_views=metrics.avg_views,
            country=channel.country,
            engagement_rate=metrics.engagement_rate,
            integrity_badge=candidate.integrity.get("badge", "needs_review"),
            base=tuple(base) if base else None,
        )
        threshold = self.workspace.settings.get("min_queue_score", DEFAULT_MIN_QUEUE_SCORE)
        queued = closer.ai_score >= threshold
        with self.ctx.db.session() as s:
            creator = Creator(
                workspace_id=self.workspace.id,
                platform=channel.platform,
                platform_id=channel.platform_id,
                handle=channel.handle,
                title=channel.title,
                description=channel.description,
                url=channel.url,
                avatar_url=channel.avatar_url,
                country=channel.country,
                declared_language=channel.language,
                spoken_language=candidate.language,
                spoken_confidence=candidate.speech.get("confidence", 0.0),
                subscribers=channel.subscribers,
                total_views=channel.total_views,
                video_count=channel.video_count,
                **vars(metrics),
                integrity_badge=candidate.integrity.get("badge", "needs_review"),
                integrity_score=candidate.integrity.get("score", 50),
                integrity_notes=candidate.integrity.get("notes", []),
                brand_safety=candidate.speech.get("flags", []),
                speech=candidate.speech,
                email=contacts.email,
                emails=contacts.emails,
                discord=contacts.discord,
                twitter=contacts.twitter,
                instagram=contacts.instagram,
                links=contacts.links,
                query_id=query.id if query else None,
                campaign_id=query.campaign_id if query else None,
                source_type=source_type,
                ai_score=closer.ai_score,
                promo_score=closer.promo_score,
                committee=committee.model_dump(),
                pitch_hook=closer.pitch_hook,
                recommended_format=closer.recommended_format,
                cpm_low=price.cpm_low,
                cpm_high=price.cpm_high,
                status="pending" if queued else "filtered",
                filtered_reason="" if queued else f"Scored {closer.ai_score}, below the queue minimum of {threshold}",
            )
            for key, value in (extra or {}).items():
                setattr(creator, key, value)
            excerpts = candidate.speech.get("excerpts", {})
            creator.videos = [
                CreatorVideo(
                    video_id=v.video_id,
                    title=v.title,
                    description=v.description[:4000],
                    published_at=v.published_at,
                    duration_seconds=v.duration_seconds,
                    is_short=v.is_short,
                    views=v.views,
                    likes=v.likes,
                    comments=v.comments,
                    thumbnail_url=v.thumbnail_url,
                    transcript_language=excerpts.get(v.video_id, {}).get("language", ""),
                    transcript_excerpt=excerpts.get(v.video_id, {}).get("text", ""),
                )
                for v in videos_unique(candidate.videos)
            ]
            s.add(creator)
            s.flush()
            if twin := fraud.same_person(s, self.workspace.id, creator, channel.platform):
                self.link_person(s, creator, twin)
            if creator.status == "pending":
                record(
                    s,
                    self.workspace.id,
                    "found",
                    f"{channel.title} scored {closer.ai_score} and joined the queue",
                    "success",
                    creator_id=creator.id,
                    score=closer.ai_score,
                )
                emit(
                    s,
                    self.workspace.id,
                    "creator.found",
                    {"creator_id": creator.id, "title": creator.title, "score": creator.ai_score},
                )
                return "queued"
            record(
                s,
                self.workspace.id,
                "filter",
                f"Passed on {channel.title}: {creator.filtered_reason}",
                creator_id=creator.id,
            )
            return "filtered"


CONTACT_FIELDS = ("email", "emails", "discord", "twitter", "instagram")


@dataclass
class Profile:
    """What identity checks need to know about a channel that is not stored yet."""

    handle: str
    email: str
    emails: list[str]
    discord: str
    twitter: str
    instagram: str


def videos_unique(videos: list[VideoData]) -> list[VideoData]:
    return list({v.video_id: v for v in videos}.values())
