"""What a creator's score is made of, in points that add up to it. The page turns these into bars and sentences."""

from __future__ import annotations

from typing import Any

from ..db.models import Creator
from .heuristics import RISK_FREE, RISK_WEIGHT, RIVAL_POINTS, WEIGHTS, reach

Part = dict[str, Any]


def settle(parts: list[Part], total: int) -> list[Part]:
    """Round the points so that what is shown adds up to the score exactly."""
    exact = [part["points"] for part in parts]
    whole = [round(points) for points in exact]
    gap = total - sum(whole)
    if abs(gap) <= len(parts):  # rounding: give it to the parts that lost the most by it
        order = sorted(range(len(parts)), key=lambda i: (exact[i] - whole[i]) * (1 if gap > 0 else -1), reverse=True)
        for i in order[: abs(gap)]:
            whole[i] += 1 if gap > 0 else -1
        gap = 0
    found = [part | {"points": points} for part, points in zip(parts, whole, strict=True)]
    if gap:  # the score was kept between its limits
        found.append({"key": "limit", "points": gap, "of": abs(gap)})
    return found


def creator_parts(c: Creator) -> list[Part]:
    """Exact points when rules scored it. When the AI did, its own marks out of 100, because it weighs them itself."""
    committee = c.committee or {}
    scout, auditor, closer = (committee.get(name) for name in ("scout", "auditor", "closer"))
    if not (scout and auditor and closer):
        return []
    marks = {name: scout[f"{name}_score"] for name in ("niche", "language", "region")}
    adjusted = [{"key": "rule", "points": a["points"], "of": abs(a["points"]), "rule": a["rule"]}
                for a in committee.get("adjustments", [])]  # fmt: skip
    if committee.get("mode") == "llm":
        parts = [{"key": name, "points": mark, "of": 100} for name, mark in marks.items()]
        parts.append({"key": "promo", "points": c.promo_score, "of": 100})
        parts.append({"key": "risk", "points": -auditor["risk_score"], "of": 100})
        return parts + adjusted
    marks["reach"] = reach(c.view_sub_ratio, c.engagement_rate)
    parts = [
        {"key": name, "points": WEIGHTS[name] * mark, "of": round(WEIGHTS[name] * 100)} for name, mark in marks.items()
    ]
    if (risk := max(0, auditor["risk_score"] - RISK_FREE)) > 0:
        parts.append({"key": "risk", "points": -RISK_WEIGHT * risk, "of": round(RISK_WEIGHT * (100 - RISK_FREE))})
    if c.competitor_id:
        parts.append({"key": "rival", "points": RIVAL_POINTS, "of": RIVAL_POINTS})
    return settle(parts + adjusted, c.ai_score)
