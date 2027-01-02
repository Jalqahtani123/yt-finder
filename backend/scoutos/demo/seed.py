"""Fill a demo workspace with a month of believable history."""

from __future__ import annotations

import random
import secrets
from collections import Counter
from datetime import timedelta
from typing import Any

from sqlalchemy import and_, select
from sqlalchemy.orm import Session, aliased

from ..agents.heuristics import heuristic_committee
from ..agents.schemas import Candidate
from ..core.clock import pacific_day, utcnow
from ..core.crypto import Crypto
from ..db.models import (
    ActivityLog,
    AIFeedbackRule,
    Campaign,
    Competitor,
    Creator,
    CreatorLink,
    CreatorVideo,
    Entity,
    FeedbackEvent,
    LaunchWave,
    OutreachMessage,
    PitchTemplate,
    PromoCampaign,
    PromoSnapshot,
    Query,
    QuotaUsage,
    TelemetryEvent,
    Workspace,
)
from ..discovery.fraud import blacklist
from ..discovery.metrics import compute_metrics
from ..learning.rules import Facts, describe, matches
from ..outreach.pricing import estimate_price
from ..presets.loader import create_workspace
from ..youtube.contacts import parse_contacts
from .places import seed_places
from .source import DemoSource

PRODUCTS = {
    "gaming": ("Northwind Realms", "A survival server with weekly events and no pay-to-win ranks."),
    "indie_games": ("Lantern Hollow", "A cozy mystery about a lighthouse town, out this spring."),
    "saas": ("Tidyboard", "A shared planner that turns meeting notes into tasks."),
    "ecommerce": ("Oak & Ember", "Small-batch candles poured by hand."),
    "custom": ("Fieldnote", "A small product with a loyal audience."),
}
REASONS = [
    "WRONG_LANGUAGE",
    "WRONG_NICHE",
    "LOW_QUALITY_OR_DEAD",
    "TOO_BIG_OR_SMALL",
    "NO_CONTACT_INFO",
    "BAD_PROMO_FIT",
    "WRONG_REGION",
]
STAGES = ["approved", "approved", "drafted", "contacted", "contacted", "replied", "booked", "booked", "declined"]


def seed_demo(s: Session, crypto: Crypto, preset: str = "indie_games") -> Workspace:
    existing = s.scalar(select(Workspace).where(Workspace.is_demo))
    if existing:
        return existing
    rng = random.Random(20260101)
    product, pitch = PRODUCTS[preset]
    workspace = create_workspace(
        s,
        name=f"Demo: {product}",
        preset_id=preset,
        product_name=product,
        product_pitch=pitch,
        product_url="https://example.com",
        sender_name="Sam",
        target_languages=["en"],
    )
    workspace.is_demo = workspace.onboarded = True
    token = secrets.token_urlsafe(24)
    workspace.telemetry_token_enc, workspace.telemetry_token_hash = crypto.encrypt(token), crypto.digest(token)
    if not workspace.keywords:
        workspace.keywords = ["behind the scenes", "studio vlog"]
        s.add_all(Query(workspace_id=workspace.id, text=k, language="en") for k in workspace.keywords)
        s.flush()
    now = utcnow()
    campaign = Campaign(
        workspace_id=workspace.id,
        name="Spring push",
        description="Launch month sponsorships",
        budget=6000,
        keywords=workspace.keywords[:3],
        languages=["en"],
        regions=["US", "GB"],
        starts_on=(now - timedelta(days=20)).date(),
        ends_on=(now + timedelta(days=69)).date(),
    )
    competitor = Competitor(
        workspace_id=workspace.id,
        name="Rival Co",
        domains=["rival.example"],
        keywords=["use code rival"],
        last_scanned_at=now - timedelta(hours=9),
    )
    s.add_all([campaign, competitor])
    s.flush()

    queries = list(s.scalars(select(Query).where(Query.workspace_id == workspace.id)))
    strength = {q.id: rng.uniform(0.25, 0.85) for q in queries}
    templates = list(
        s.scalars(
            select(PitchTemplate).where(PitchTemplate.workspace_id == workspace.id, PitchTemplate.kind == "initial")
        )
    )
    source = DemoSource(workspace)
    creators: list[Creator] = []
    booked: list[Creator] = []
    for index in range(96):
        age = timedelta(days=29 * (1 - (index / 95) ** 0.8), hours=rng.uniform(0, 3))
        query = rng.choice(queries)
        channel = source.channel(f"demo-seed-{preset}-{index:03d}")
        if index % 4:  # most finds match the target audience, as they would after some learning
            channel.country, channel.language = rng.choice([("US", "en"), ("GB", "en"), ("CA", "en"), ("AU", "en")])
        videos = source.videos(channel)
        metrics = compute_metrics(channel, videos)
        contacts = parse_contacts(channel.description)
        candidate = Candidate(channel, videos, metrics, contacts)
        suspected = metrics.engagement_rate < 0.012
        candidate.integrity = {
            "badge": "suspected" if suspected else ("verified" if metrics.engagement_rate > 0.03 else "needs_review"),
            "score": 24 if suspected else 86,
            "notes": ["Likes and comments are far below normal for these views"] if suspected else [],
        }
        committee = heuristic_committee(candidate, workspace)
        price = estimate_price(
            preset=preset,
            fmt=committee.closer.recommended_format,
            avg_views=metrics.avg_views,
            country=channel.country,
            engagement_rate=metrics.engagement_rate,
        )
        creator = Creator(
            workspace_id=workspace.id,
            platform_id=channel.platform_id,
            handle=channel.handle,
            title=channel.title,
            description=channel.description,
            url=channel.url,
            country=channel.country,
            declared_language=channel.language,
            spoken_language=channel.language,
            spoken_confidence=round(rng.uniform(0.86, 0.99), 2),
            subscribers=channel.subscribers,
            total_views=channel.total_views,
            video_count=channel.video_count,
            **vars(metrics),
            integrity_badge=candidate.integrity["badge"],
            integrity_score=candidate.integrity["score"],
            integrity_notes=candidate.integrity["notes"],
            email=contacts.email,
            emails=contacts.emails,
            discord=contacts.discord,
            instagram=contacts.instagram,
            links=contacts.links,
            query_id=query.id,
            ai_score=committee.closer.ai_score,
            promo_score=committee.closer.promo_score,
            committee=committee.model_dump(),
            pitch_hook=committee.closer.pitch_hook,
            recommended_format=committee.closer.recommended_format,
            cpm_low=price.cpm_low,
            cpm_high=price.cpm_high,
            speech={
                "language": channel.language,
                "confidence": 0.95,
                "energy": rng.choice(["calm", "lively", "high"]),
                "words_per_minute": rng.randrange(120, 190),
                "flags": [],
                "sponsors": [],
            },
            source_type="competitor_match" if index % 13 == 0 else ("lookalike" if index % 7 == 0 else "search"),
            competitor_id=competitor.id if index % 13 == 0 else None,
            found_at=now - age,
        )
        creator.videos = [
            CreatorVideo(
                video_id=v.video_id,
                title=v.title,
                description=v.description,
                published_at=v.published_at,
                duration_seconds=v.duration_seconds,
                is_short=v.is_short,
                views=v.views,
                likes=v.likes,
                comments=v.comments,
            )
            for v in videos
        ]
        s.add(creator)
        s.flush()
        query.runs += rng.random() < 0.4
        query.found += 1
        query.last_run_at = max(query.last_run_at or creator.found_at, creator.found_at)
        creators.append(creator)
        if index >= 80:
            continue  # leaves a fresh queue to review
        # Approval odds climb over the month, which is the story the precision chart tells.
        good = rng.random() < 0.25 + 0.3 * strength[query.id] + 0.4 * index / 80
        reviewed = min(now - timedelta(minutes=5), creator.found_at + timedelta(hours=rng.uniform(1, 20)))
        reason = "" if good else rng.choice(REASONS[: 3 + index % 5])
        action = (
            ("strong_approve" if rng.random() < 0.2 else "approve")
            if good
            else ("ban" if rng.random() < 0.12 else "reject")
        )
        event = FeedbackEvent(
            workspace_id=workspace.id,
            creator_id=creator.id,
            query_id=query.id,
            action=action,
            score={"approve": 1, "strong_approve": 2, "reject": -1, "ban": -3}[action],
            reason_code=reason,
            ai_score=creator.ai_score,
            created_at=reviewed,
        )
        s.add(event)
        s.flush()
        creator.reviewed_at = reviewed
        if good:
            query.approved += 1
            creator.status, creator.stage = "approved", rng.choice(STAGES)
            if not creator.email:
                creator.stage = "approved"
            if creator.stage == "booked":
                booked.append(creator)
        else:
            query.rejected += 1
            creator.status = "banned" if action == "ban" else "rejected"
            s.add(
                AIFeedbackRule(
                    workspace_id=workspace.id,
                    kind="penalty",
                    reason_code=reason,
                    source="feedback",
                    creator_id=creator.id,
                    feedback_id=event.id,
                    pattern=creator.title,
                    description=f"{creator.title}: {reason.replace('_', ' ').lower()}",
                    created_at=reviewed,
                    meta={
                        "language": creator.spoken_language,
                        "country": creator.country,
                        "shorts_ratio": creator.shorts_ratio,
                        "subscribers": creator.subscribers,
                    },
                )
            )
    for query in queries:
        reviewed = query.approved + query.rejected
        if reviewed >= 4 and query.approved / reviewed >= 0.6:
            query.status = "boosted"
        elif reviewed >= 8 and query.approved / reviewed < 0.15:
            query.status = "retired"
    _rules(s, workspace, creators)
    for creator in creators:
        if creator.status == "banned":
            blacklist(s, creator, "Banned during review")
    _pipeline(s, workspace, creators, booked, templates, campaign, rng)
    peers = [c for c in creators if c.status in ("approved", "pending")]
    pairs = [(peers[i], peers[i + step]) for i in range(0, len(peers) - 5, 5) for step in (1, 2, 4)]
    for source_creator, target in pairs:
        if rng.random() < 0.8:
            s.add(
                CreatorLink(
                    workspace_id=workspace.id,
                    source_id=source_creator.id,
                    target_id=target.id,
                    target_ref=target.platform_id,
                    kind=rng.choice(["mention", "featured"]),
                    crawled=True,
                )
            )
    day = pacific_day()
    s.add_all(
        [
            QuotaUsage(workspace_id=workspace.id, day=day, bucket="search", used=23),
            QuotaUsage(workspace_id=workspace.id, day=day, bucket="general", used=418),
        ]
    )
    seed_places(s, workspace, now)
    _found_again(s, workspace.id)
    lines = [
        ("engine", "info", "Demo workspace ready. Press Run one cycle to watch it work."),
        ("learning", "info", "Learned a new filter: skip channels where 90% of uploads are Shorts"),
        ("found", "success", f"{creators[-1].title} scored {creators[-1].ai_score} and joined the queue"),
        ("filter", "info", "Passed on 3 channels that match your filters"),
        ("search", "info", f"Searching YouTube for \u201c{queries[0].text}\u201d"),
    ]
    for offset, (kind, level, message) in enumerate(reversed(lines)):
        s.add(
            ActivityLog(
                workspace_id=workspace.id,
                kind=kind,
                level=level,
                message=message,
                created_at=now - timedelta(minutes=12 - 2 * offset),
            )
        )
    s.flush()
    return workspace


def _found_again(s: Session, workspace_id: int) -> None:
    """One creator and one place that are in the queue although they are known already, so there is a pair to compare."""

    def pairs(model: type[Creator] | type[Entity], *same: str) -> list[Any]:
        new, old = aliased(model), aliased(model)
        alike = [getattr(new, name) == getattr(old, name) for name in ("workspace_id", *same)]
        found = select(new, old).join(old, and_(*alike)).order_by(new.ai_score.desc())
        mine = (new.workspace_id == workspace_id, new.status == "pending", old.status == "approved")
        return list(s.execute(found.where(*mine)))

    for new, old in pairs(Creator, "title")[1:2]:
        new.email, new.emails = old.email, [old.email]
    for new, old in pairs(Entity, "title", "city")[:1]:
        new.lat, new.lng, new.source_plugin = old.lat + 0.0005, old.lng, "csv-import"
    s.flush()


def _rules(s: Session, workspace: Workspace, creators: list[Creator]) -> None:
    """Filters that follow from the rejections above, so each can show the decisions it came from."""
    rejected = [c for c in creators if c.status in ("rejected", "banned")]
    for creator in rejected[:3]:
        creator.description += " Weekly giveaway for subscribers!"
    for creator in rejected[3:6]:
        creator.shorts_ratio = max(creator.shorts_ratio, 0.92)
    found = [
        ("shorts_ratio", "gt", "0.85", "BAD_PROMO_FIT", "active"),
        ("text", "contains", "giveaway", "LOW_QUALITY_OR_DEAD", "active"),
    ]
    for language, _ in Counter(c.spoken_language for c in rejected if c.spoken_language != "en").most_common(1):
        found.append(("language", "equals", language, "WRONG_LANGUAGE", "suggested"))
    learned = [
        AIFeedbackRule(field=field, operator=operator, pattern=pattern, reason_code=reason, status=status, hits=0)
        for field, operator, pattern, reason, status in found
    ]
    for rule, days in zip(learned, (23, 18, 1), strict=False):  # before the first clip it kept out
        rule.created_at = utcnow() - timedelta(days=days)
        rule.workspace_id, rule.kind, rule.source = workspace.id, "filter", "learned"
        rule.description = describe(rule.field, rule.operator, rule.pattern)
        rule.evidence_count = sum(matches(rule, Facts.of(c)) for c in rejected)
    s.add_all(learned)
    words = "Prefer creators who talk on camera or over gameplay."
    s.add(AIFeedbackRule(workspace_id=workspace.id, kind="guidance", source="manual", description=words,
                         created_at=utcnow() - timedelta(days=9)))  # fmt: skip
    s.flush()
    now = utcnow()
    for index in range(9):
        rule = learned[index % 3 == 2]  # every third one mentions a giveaway
        rule.hits += 1
        s.add(
            Creator(
                workspace_id=workspace.id,
                platform_id=f"demo-avoided-{index}",
                title=f"Clip Stream {index + 1}",
                description="Weekly giveaway for subscribers!" if rule is learned[1] else "",
                status="filtered",
                filtered_reason=rule.description,
                filtered_rule_id=rule.id,
                shorts_ratio=0.2 if rule is learned[1] else 0.95,
                subscribers=20_000,
                found_at=now - timedelta(days=22 - index * 2.4),
            )
        )


def _pipeline(s, workspace, creators, booked, templates, campaign, rng) -> None:
    now = utcnow()
    for creator in creators:
        if creator.stage not in ("drafted", "contacted", "replied", "booked", "declined"):
            continue
        template = rng.choice(templates)
        sent = creator.stage != "drafted"
        when = creator.reviewed_at + timedelta(hours=6)
        message = OutreachMessage(
            workspace_id=workspace.id,
            creator_id=creator.id,
            template_id=template.id,
            to_email=creator.email,
            subject=f"{creator.title} x {workspace.product_name}",
            body=f"Hi {creator.title},\n\n{creator.pitch_hook}\n\n{workspace.product_pitch}\n\nWhat do you charge?\n\nSam",
            status="simulated" if sent else "draft",
            dry_run=sent,
            sent_at=when if sent else None,
            created_at=when,
        )
        s.add(message)
        if not sent:
            continue
        template.sends += 1
        if creator.stage in ("replied", "booked", "declined"):
            template.replies += 1
            declined = creator.stage == "declined"
            template.positives += not declined
            price = None if declined else float(round(creator.avg_views * rng.uniform(0.012, 0.03) / 10) * 10 + 40)
            s.add(
                OutreachMessage(
                    workspace_id=workspace.id,
                    creator_id=creator.id,
                    template_id=template.id,
                    direction="in",
                    from_email=creator.email,
                    subject=f"Re: {message.subject}",
                    status="received",
                    body="Thanks, but I'm not taking sponsors right now."
                    if declined
                    else f"Hey Sam, sounds fun. I charge ${price:,.0f} for that. Next opening is in two weeks.",
                    classification="DECLINED" if declined else "SENT_PRICE",
                    classification_confidence=0.93,
                    quoted_price=price,
                    quoted_currency="" if declined else "USD",
                    created_at=min(now, when + timedelta(hours=30)),
                )
            )
    wave = LaunchWave(
        workspace_id=workspace.id,
        name="Launch weekend",
        stagger_minutes=30,
        drop_at=(now + timedelta(days=9)).replace(hour=17, minute=0, second=0, microsecond=0),
    )
    s.add(wave)
    s.flush()
    for index, creator in enumerate(booked):
        code = f"{creator.handle.strip('@')[:10].upper()}"
        live = index < 4
        live_at = now - timedelta(days=9 + index * 3) if live else None
        price = max(60.0, round(creator.avg_views * (creator.cpm_low + creator.cpm_high) / 2000 / 5) * 5)
        promo = PromoCampaign(
            workspace_id=workspace.id,
            creator_id=creator.id,
            campaign_id=campaign.id,
            wave_id=None if live else wave.id,
            format=creator.recommended_format,
            price=price,
            tracking_code=code,
            tracking_url=f"https://example.com/?ref={code}",
            drop_at=live_at or wave.drop_at,
            live_at=live_at,
            video_id=creator.videos[0].video_id if live else "",
            video_url=creator.url if live else "",
            status="live" if live else "booked",
            guard_status=("ok" if index != 2 else "alert") if live else "waiting",
            share_token=secrets.token_urlsafe(24),
        )
        s.add(promo)
        s.flush()
        if not live:
            continue
        for label, delta, growth in (
            ("T+1h", timedelta(hours=1), 0.08),
            ("T+24h", timedelta(days=1), 0.41),
            ("T+7d", timedelta(days=7), 0.93),
            ("T+30d", timedelta(days=30), 1.12),
        ):
            due = live_at + delta
            missing = index == 2 and label == "T+7d"
            done = due < now
            s.add(
                PromoSnapshot(
                    promo_id=promo.id,
                    label=label,
                    due_at=due,
                    taken_at=due if done else None,
                    status=("missing_link" if missing else "ok") if done else "pending",
                    link_present=(not missing) if done else None,
                    views=(views := int(creator.avg_views * growth) if done else 0),
                    likes=int(views * creator.engagement_rate * 0.9),
                    comments=int(views * creator.engagement_rate * 0.1),
                    detail="The tracking link is no longer in the description" if missing else "",
                )
            )
        joins = rng.randrange(18, 60)
        for n in range(joins):
            when = live_at + timedelta(hours=rng.uniform(0.2, 90))
            events = [("signup", when, 0.0)]
            if rng.random() < 0.45:
                events.append(("retained_d1", when + timedelta(days=1), 0.0))
            if rng.random() < 0.22:
                events.append(("retained_d7", when + timedelta(days=7), 0.0))
            if rng.random() < 0.15:
                events.append(("revenue", when + timedelta(hours=2), float(rng.choice([5, 10, 20]))))
            for kind, at, value in events:
                if at < now:
                    s.add(
                        TelemetryEvent(
                            workspace_id=workspace.id,
                            promo_id=promo.id,
                            tracking_code=code,
                            event_type=kind,
                            event_id=f"demo-{promo.id}-{n}-{kind}",
                            user_hash=f"demo-{promo.id}-{n}",
                            value=value,
                            currency="USD" if value else "",
                            occurred_at=at,
                        )
                    )
