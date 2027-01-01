"""Rule-based committee. Runs when no AI provider is connected, and as the fallback if one fails."""

from __future__ import annotations

import re

from ..db.models import Workspace
from .schemas import AuditorReport, Candidate, CloserReport, Committee, ScoutReport

# Each mark out of 100 counts this much. Concerns take points away, once there is more than the usual doubt.
WEIGHTS = {"niche": 0.385, "language": 0.175, "region": 0.14, "reach": 0.3}
RISK_FREE, RISK_WEIGHT, RIVAL_POINTS = 5, 0.6, 5
_STOP = {"the", "and", "for", "with", "best", "to", "my", "of", "in", "a", "how", "this", "i", "it", "on", "video"}


def _terms(phrases: list[str]) -> set[str]:
    return {w for p in phrases for w in re.findall(r"[^\W_]{3,}", p.lower())} - _STOP


def niche_score(candidate: Candidate, workspace: Workspace) -> int:
    phrases = [k.lower() for k in workspace.keywords]
    if not phrases:
        return 55
    words = set(re.findall(r"[^\W_]{3,}", candidate.text))
    terms = _terms(phrases)
    overlap = len(terms & words) / max(1, min(len(terms), 8))
    exact = sum(p in candidate.text for p in phrases)
    return min(100, round(30 + 55 * min(1.0, overlap) + 10 * min(exact, 2)))


def scout(candidate: Candidate, workspace: Workspace) -> ScoutReport:
    m, language = candidate.metrics, candidate.language
    niche = niche_score(candidate, workspace)
    targets = workspace.target_languages
    if not targets:
        language_score = 80
    elif not language:
        language_score = 50
    else:
        language_score = 95 if language in targets else 10
    regions, country = workspace.target_regions, candidate.channel.country
    if not regions:
        region_score = 75
    elif not country:
        region_score = 50
    else:
        region_score = 95 if country in regions else 30
    strengths = []
    if m.view_sub_ratio >= 0.15:
        strengths.append(f"Videos reach {m.view_sub_ratio:.0%} of subscribers")
    if m.engagement_rate >= 0.05:
        strengths.append(f"{m.engagement_rate:.1%} of viewers like or comment")
    if m.uploads_per_week >= 1:
        strengths.append(f"Uploads about {m.uploads_per_week:.1f} times a week")
    if candidate.contacts.email:
        strengths.append("Lists a business email")
    fit = "Strong" if niche >= 75 else "Partial" if niche >= 50 else "Weak"
    return ScoutReport(
        niche_score=niche,
        language_score=language_score,
        region_score=region_score,
        strengths=strengths[:3],
        summary=f"{fit} niche match based on {len(candidate.videos)} recent videos.",
    )


def auditor(candidate: Candidate, workspace: Workspace) -> AuditorReport:
    m, risk, objections = candidate.metrics, 5, []

    def object_(points: int, text: str) -> None:
        nonlocal risk
        risk += points
        objections.append(text)

    if m.is_dead:
        days = m.days_since_upload
        object_(45, f"No upload in {days} days" if days is not None else "No recent uploads found")
    if m.shorts_ratio >= 0.8:
        object_(25, f"{m.shorts_ratio:.0%} of recent uploads are Shorts")
    if 0 < m.engagement_rate < 0.01:
        object_(25, f"Only {m.engagement_rate:.1%} of viewers like or comment")
    if m.view_sub_ratio and m.view_sub_ratio < 0.02:
        object_(20, f"Videos reach only {m.view_sub_ratio:.1%} of subscribers")
    if workspace.target_languages and candidate.language and candidate.language not in workspace.target_languages:
        object_(40, f"Speaks {candidate.language}, not {', '.join(workspace.target_languages)}")
    if not candidate.contacts.email and not candidate.contacts.discord:
        object_(8, "No public email or Discord")
    if candidate.integrity.get("badge") == "suspected":
        object_(35, "; ".join(candidate.integrity.get("notes", [])[:2]) or "Audience looks artificial")
    for flag in candidate.speech.get("flags", []):
        object_(15, f"Transcript flagged for {flag.replace('_', ' ')}")
    risk = min(100, risk)
    return AuditorReport(
        risk_score=risk,
        recommend_reject=risk >= 60,
        objections=objections,
        summary=objections[0] + "." if objections else "Found no reason to reject.",
    )


def recommended_format(candidate: Candidate) -> str:
    m = candidate.metrics
    if m.shorts_ratio >= 0.7:
        return "shorts"
    return "dedicated" if m.view_sub_ratio >= 0.2 and candidate.channel.subscribers < 50_000 else "integration"


def default_hook(candidate: Candidate) -> str:
    moment = candidate.speech.get("moment")
    video = next((v for v in candidate.videos if not v.is_short), None) or next(iter(candidate.videos), None)
    if moment and moment.get("title"):
        return f"In \u201c{moment['title']}\u201d you said \u201c{moment['quote']}\u201d, and that is why I'm writing."
    if video:
        return f"Your recent video \u201c{video.title}\u201d is what made me write."
    return "I've been looking for creators who cover exactly what you cover."


def reach(view_sub_ratio: float, engagement_rate: float) -> float:
    return min(100.0, 40 + view_sub_ratio * 200 + engagement_rate * 400)


def closer(candidate: Candidate, s: ScoutReport, a: AuditorReport) -> CloserReport:
    seen = reach(candidate.metrics.view_sub_ratio, candidate.metrics.engagement_rate)
    marks = {"niche": s.niche_score, "language": s.language_score, "region": s.region_score, "reach": seen}
    score = sum(WEIGHTS[name] * mark for name, mark in marks.items()) - RISK_WEIGHT * max(0, a.risk_score - RISK_FREE)
    promo = 0.6 * seen + 0.4 * s.niche_score - 0.4 * a.risk_score
    if candidate.competitor:
        score += RIVAL_POINTS
    verdict = "The fit outweighs the concerns." if score >= 60 else "The concerns outweigh the fit."
    return CloserReport(
        ai_score=score,
        promo_score=promo,
        recommended_format=recommended_format(candidate),
        pitch_hook=default_hook(candidate),
        reasoning=f"{s.summary} {a.summary} {verdict}",
    )


def heuristic_committee(candidate: Candidate, workspace: Workspace) -> Committee:
    s = scout(candidate, workspace)
    a = auditor(candidate, workspace)
    return Committee(scout=s, auditor=a, closer=closer(candidate, s, a), mode="heuristic")
