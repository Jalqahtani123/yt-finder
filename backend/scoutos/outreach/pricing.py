"""Fair-price estimates from transparent rules of thumb. Workspaces can override the base CPM."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

BASE_CPM = {
    "gaming": (10.0, 20.0),
    "indie_games": (12.0, 22.0),
    "saas": (25.0, 50.0),
    "ecommerce": (15.0, 30.0),
    "custom": (12.0, 25.0),
}
FORMAT_FACTOR = {"shorts": 0.45, "integration": 1.0, "dedicated": 1.6}
TIER_1 = {"US", "CA", "GB", "AU", "NZ", "IE", "DE", "AT", "CH", "NL", "BE", "SE", "NO", "DK", "FI"}
TIER_2 = {"FR", "ES", "IT", "PT", "PL", "CZ", "JP", "KR", "SG", "AE", "SA", "QA", "KW", "IL", "HK", "TW"}


@dataclass
class PriceEstimate:
    cpm_low: float
    cpm_high: float
    price_low: float
    price_high: float
    expected_views: int
    format: str
    factors: list[dict[str, Any]] = field(default_factory=list)

    @property
    def midpoint(self) -> float:
        return (self.price_low + self.price_high) / 2

    def as_dict(self) -> dict[str, Any]:
        return asdict(self) | {"midpoint": round(self.midpoint, 2)}


def estimate_price(
    *,
    preset: str,
    fmt: str,
    avg_views: float,
    country: str = "",
    engagement_rate: float = 0.0,
    integrity_badge: str = "needs_review",
    base: tuple[float, float] | None = None,
) -> PriceEstimate:
    low, high = base or BASE_CPM.get(preset, BASE_CPM["custom"])
    factors: list[dict[str, Any]] = [{"label": "Base CPM for this niche", "value": f"{low:g} to {high:g}"}]

    def apply(label: str, factor: float) -> None:
        nonlocal low, high
        low, high = low * factor, high * factor
        if factor != 1.0:
            factors.append({"label": label, "value": f"x{factor:g}"})

    apply(f"{fmt.capitalize()} format", FORMAT_FACTOR.get(fmt, 1.0))
    if country in TIER_1:
        region = 1.0
    elif country in TIER_2:
        region = 0.75
    else:
        region = 0.6 if country else 0.8
    apply("Audience region" if country else "Region unknown", region)
    if engagement_rate >= 0.06:
        apply("Strong engagement", 1.15)
    elif 0 < engagement_rate < 0.015:
        apply("Weak engagement", 0.8)
    if integrity_badge == "suspected":
        apply("Suspected fake or dead audience", 0.4)
    views = max(0, round(avg_views))
    return PriceEstimate(
        cpm_low=round(low, 2),
        cpm_high=round(high, 2),
        price_low=round(low * views / 1000, 2),
        price_high=round(high * views / 1000, 2),
        expected_views=views,
        format=fmt,
        factors=factors,
    )
