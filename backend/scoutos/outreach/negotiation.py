"""Compare a creator's price with a fair one and suggest what to answer."""

from __future__ import annotations

import re
from typing import Any

from ..db.models import Creator, Workspace
from .classify import prices
from .pricing import PriceEstimate, estimate_price

FORMATS = (
    ("shorts", re.compile(r"\b(shorts?|tiktoks?|reels?|vertical)\b", re.I)),
    ("dedicated", re.compile(r"\b(dedicated|full video|entire video|standalone)\b", re.I)),
    (
        "integration",
        re.compile(r"\b(integrat\w+|mention|segment|pre-?roll|mid-?roll|shout-?out|\d+ ?(s|sec\w*))\b", re.I),
    ),
)


def fair_price(workspace: Workspace, c: Creator, fmt: str | None = None) -> PriceEstimate:
    base = workspace.settings.get("cpm_base")
    return estimate_price(
        preset=workspace.preset,
        fmt=fmt or c.recommended_format or "integration",
        avg_views=c.avg_views,
        country=c.country,
        engagement_rate=c.engagement_rate,
        integrity_badge=c.integrity_badge,
        base=(float(base[0]), float(base[1])) if base else None,
    )


def nice(value: float) -> float:
    """Round to what a person would write: 5s below 200, 10s below 1,000, 50s above."""
    step = 5 if value < 200 else 10 if value < 1000 else 50
    return float(max(step, round(value / step) * step))


def money(value: float, currency: str) -> str:
    symbol = {"USD": "$", "EUR": "€", "GBP": "£"}.get(currency)
    return f"{symbol}{value:,.0f}" if symbol else f"{value:,.0f} {currency}"


def advise(
    workspace: Workspace, c: Creator, quote: float, currency: str = "", fmt: str | None = None
) -> dict[str, Any]:
    fair = fair_price(workspace, c, fmt)
    ours, currency = workspace.currency, currency or workspace.currency
    result: dict[str, Any] = {
        "quote": quote,
        "currency": currency,
        "format": fair.format,
        "fair": fair.as_dict(),
        "quote_cpm": round(1000 * quote / fair.expected_views, 2) if fair.expected_views else None,
    }
    if currency != ours or not fair.expected_views:
        reason = "currency" if currency != ours else "no_views"
        return result | {"verdict": "unknown", "reason": reason, "recommended": None, "options": []}
    ratio = quote / fair.price_high if fair.price_high else 9.0
    verdict = "good" if quote <= fair.midpoint else "fair" if ratio <= 1 else "high" if ratio <= 1.6 else "too_high"
    counter = nice(min(quote * 0.95, fair.midpoint if ratio > 1 else quote * 0.9))
    base = nice(min(fair.price_low, quote * 0.6))
    # The bonus reaches the asking price only if the video brings one result per 100 expected views.
    expected = max(1, round(fair.expected_views / 100))
    bonus = max(0.5, round((min(quote, fair.price_high * 1.2) - base) / expected * 2) / 2)
    cap = nice(max(quote, base))
    name, sender = c.title, workspace.sender_name or workspace.name
    kpi, slot = workspace.kpi_label or "user", "Which dates work for you?"
    views = f"{fair.expected_views:,}"
    options = [
        {
            "id": "accept",
            "price": quote,
            "message": f"Hi {name},\n\n{money(quote, ours)} works for us. {slot} I'll send a short brief with your "
            f"tracking code as soon as we have one.\n\nThanks,\n{sender}",
        },
        {
            "id": "counter",
            "price": counter,
            "message": f"Hi {name},\n\nThanks for the quick answer. Your recent videos average about {views} views, "
            f"so we've set aside {money(counter, ours)} for this one. If that works, we can confirm today and pay on "
            f"publication. {slot}\n\nThanks,\n{sender}",
        },
        {
            "id": "hybrid",
            "price": base,
            "bonus": bonus,
            "cap": cap,
            "message": f"Hi {name},\n\nCould we split it? {money(base, ours)} up front, plus {_exact(bonus, ours)} for "
            f"every {kpi} who signs up with your code, up to {money(cap, ours)} in total. If the video does well "
            f"you reach your rate, and I can share the numbers as they come in.\n\nThanks,\n{sender}",
        },
    ]
    recommended = {"good": "accept", "fair": "accept", "high": "counter", "too_high": "hybrid"}[verdict]
    return result | {"verdict": verdict, "reason": "", "recommended": recommended, "options": options}


def _exact(value: float, currency: str) -> str:
    symbol = {"USD": "$", "EUR": "€", "GBP": "£"}.get(currency)
    return f"{symbol}{value:,.2f}" if symbol else f"{value:,.2f} {currency}"


def rate_card(workspace: Workspace, c: Creator, text: str) -> list[dict[str, Any]]:
    """Read a pasted media kit line by line: each price is matched to the format named beside it."""
    rows = []
    for line in text.splitlines():
        found = prices(line)
        if not found:
            continue
        fmt = next((name for name, pattern in FORMATS if pattern.search(line)), None)
        amount, currency = found[0]
        advice = advise(workspace, c, amount, currency, fmt)
        rows.append({"line": line.strip()[:160], "format_found": fmt is not None, **advice})
    return rows[:12]
