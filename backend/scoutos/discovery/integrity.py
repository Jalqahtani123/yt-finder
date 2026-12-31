"""Anti-bot and engagement audit. Produces a badge, a 0-100 trust score and the evidence behind it."""

from __future__ import annotations

import re
from collections import Counter
from statistics import mean, pstdev
from typing import Any

from ..agents.schemas import Candidate
from ..agents.transcripts import detect_language

SAMPLE = 10
_SPAM = re.compile(
    r"(check (?:out )?my (?:channel|page|profile)|sub(?:scribe)? ?(?:4|for|to me)|promote (?:it|this|your)|"
    r"\bwhats ?app\b|\btelegram\b|t\.me/|free (?:robux|v-?bucks|gift)|earn \$?\d+|crypto (?:mentor|expert)|"
    r"^(?:nice|good|great|cool|awesome|amazing) (?:video|content)[!. ]*$|^first[!. ]*$)",
    re.I,
)


def _comment_checks(candidate: Candidate, targets: list[str]) -> list[tuple[int, str]]:
    comments = [c.strip() for c in candidate.comments if c.strip()]
    if len(comments) < 4:
        return []
    found = []
    spam = [c for c in comments if _SPAM.search(c)]
    copies = sum(n - 1 for n in Counter(c.lower() for c in comments).values() if n > 1)
    bad = max(len(spam), copies) / len(comments)
    if bad >= 0.3:
        found.append((30, f"{bad:.0%} of sampled comments look like spam or copies"))
    genuine = " ".join(c for c in comments if c not in spam)
    if len(genuine) >= 80:
        language, confidence = detect_language(genuine)
        spoken = candidate.language
        if language and confidence >= 0.8 and spoken and language != spoken and language not in targets:
            found.append((20, f"Comments are mostly in {language}, but the creator speaks {spoken}"))
    return found


def audit(candidate: Candidate, target_languages: list[str] | None = None) -> dict[str, Any]:
    m, videos = candidate.metrics, candidate.videos[:SAMPLE]
    on_youtube = candidate.channel.platform == "youtube"
    checks: list[tuple[int, str]] = []
    if m.is_dead:
        days = m.days_since_upload
        checks.append((60, f"No upload in {days} days" if days is not None else "No recent uploads"))
    if on_youtube and m.avg_views >= 200:
        rate = m.engagement_rate
        if rate < 0.005:
            checks.append((45, f"Only {rate:.2%} of viewers like or comment"))
        elif rate < 0.012:
            checks.append((25, f"Engagement is low at {rate:.1%}"))
        elif rate > 0.4:
            checks.append((25, f"Engagement of {rate:.0%} is implausibly high"))
    if m.view_sub_ratio and m.view_sub_ratio < 0.01:
        checks.append((25, f"Videos reach only {m.view_sub_ratio:.1%} of subscribers"))
    views = [v.views for v in videos if v.views]
    if len(views) >= 6 and mean(views) >= 500 and pstdev(views) / mean(views) < 0.04:
        checks.append((35, "Every recent video has almost the same view count"))
    if m.shorts_ratio >= 0.8:
        checks.append((10, f"{m.shorts_ratio:.0%} of recent uploads are Shorts"))
    checks += _comment_checks(candidate, target_languages or [])

    score = max(0, 100 - sum(points for points, _ in checks))
    enough = on_youtube and len(videos) >= 3
    if score < 50:
        badge = "suspected"
    elif score >= 75 and enough:
        badge = "verified"
    else:
        badge = "needs_review"
    notes = [note for _, note in sorted(checks, key=lambda c: -c[0])]
    if not enough and badge == "needs_review" and not notes:
        notes = ["Too few public numbers to verify"]
    return {"badge": badge, "score": score, "notes": notes}
