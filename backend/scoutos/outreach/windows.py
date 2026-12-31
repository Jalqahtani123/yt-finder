"""When it is a reasonable hour for a creator to receive email."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

OPENS, CLOSES = 10, 18

# One representative zone per country. Large countries use the zone where most people live.
_ZONES = {
    "US": "America/New_York", "CA": "America/Toronto", "MX": "America/Mexico_City", "BR": "America/Sao_Paulo",
    "AR": "America/Argentina/Buenos_Aires", "CL": "America/Santiago", "CO": "America/Bogota", "PE": "America/Lima",
    "GB": "Europe/London", "IE": "Europe/Dublin", "PT": "Europe/Lisbon", "ES": "Europe/Madrid", "FR": "Europe/Paris",
    "BE": "Europe/Brussels", "NL": "Europe/Amsterdam", "DE": "Europe/Berlin", "AT": "Europe/Vienna",
    "CH": "Europe/Zurich", "IT": "Europe/Rome", "DK": "Europe/Copenhagen", "NO": "Europe/Oslo",
    "SE": "Europe/Stockholm", "FI": "Europe/Helsinki", "PL": "Europe/Warsaw", "CZ": "Europe/Prague",
    "SK": "Europe/Bratislava", "HU": "Europe/Budapest", "RO": "Europe/Bucharest", "BG": "Europe/Sofia",
    "GR": "Europe/Athens", "HR": "Europe/Zagreb", "RS": "Europe/Belgrade", "UA": "Europe/Kyiv",
    "LT": "Europe/Vilnius", "LV": "Europe/Riga", "EE": "Europe/Tallinn", "TR": "Europe/Istanbul",
    "RU": "Europe/Moscow", "IL": "Asia/Jerusalem", "SA": "Asia/Riyadh", "KW": "Asia/Kuwait", "QA": "Asia/Qatar",
    "AE": "Asia/Dubai", "EG": "Africa/Cairo", "MA": "Africa/Casablanca", "NG": "Africa/Lagos", "KE": "Africa/Nairobi",
    "ZA": "Africa/Johannesburg", "PK": "Asia/Karachi", "IN": "Asia/Kolkata", "BD": "Asia/Dhaka", "LK": "Asia/Colombo",
    "TH": "Asia/Bangkok", "VN": "Asia/Ho_Chi_Minh", "ID": "Asia/Jakarta", "MY": "Asia/Kuala_Lumpur",
    "SG": "Asia/Singapore", "PH": "Asia/Manila", "TW": "Asia/Taipei", "HK": "Asia/Hong_Kong", "JP": "Asia/Tokyo",
    "KR": "Asia/Seoul", "AU": "Australia/Sydney", "NZ": "Pacific/Auckland",
}  # fmt: skip


def zone_name(country: str) -> str:
    return _ZONES.get(country.upper(), "UTC")


def next_slot(now: datetime, country: str) -> datetime:
    """`now` if the creator's local time is inside the window, otherwise the moment it next opens."""
    local = now.astimezone(ZoneInfo(zone_name(country)))
    if OPENS <= local.hour < CLOSES:
        return now
    day = local.date() + timedelta(days=local.hour >= CLOSES)
    return datetime(day.year, day.month, day.day, OPENS, tzinfo=local.tzinfo).astimezone(UTC)
