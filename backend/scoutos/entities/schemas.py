"""What a finder hands over: one draft per discovery, cleaned and bounded before it is stored."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Literal, get_args
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, field_validator, model_validator

EntityType = Literal["creator", "business", "place", "domain", "product", "person", "job", "event", "custom"]
TYPES: tuple[str, ...] = get_args(EntityType)
PLURAL = {
    "creator": "creators",
    "business": "businesses",
    "place": "places",
    "domain": "websites",
    "product": "products",
    "person": "people",
    "job": "jobs",
    "event": "events",
    "custom": "results",
}
KEY = re.compile(r"[a-z][a-z0-9_]{0,39}")
MAX_ATTRIBUTES = 40
MAX_ATTRIBUTE_BYTES = 16_000
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2066-\u2069]")
_EMAIL = re.compile(r"[\w.+-]{1,64}@(?:[\w-]+\.)+[a-z]{2,24}")
_SHARED_HOSTS = {
    "facebook.com", "instagram.com", "twitter.com", "x.com", "linktr.ee", "youtube.com", "tiktok.com", "google.com",
    "maps.google.com", "goo.gl", "linkedin.com", "tripadvisor.com", "yelp.com", "openstreetmap.org", "wixsite.com",
    "business.site", "etsy.com", "amazon.com", "ebay.com", "github.com", "medium.com",
}  # fmt: skip


def tidy(value: Any, limit: int) -> str:
    return re.sub(r"[ \t]+", " ", _CONTROL.sub("", str(value if value is not None else ""))).strip()[:limit]


def web_url(value: Any) -> str:
    """An http(s) address, or empty. Anything else (javascript:, data:, file:) must never become a link."""
    text = tidy(value, 600)
    if not text:
        return ""
    if "://" not in text and re.fullmatch(r"[\w-]+(\.[\w-]+)+([/?#].*)?", text):
        text = f"https://{text}"
    try:
        parts = urlsplit(text)
    except ValueError:
        return ""
    return text if parts.scheme in ("http", "https") and parts.hostname and not parts.username else ""


def host_of(url: str) -> str:
    return (urlsplit(url).hostname or "").lower().removeprefix("www.")


def own_host(url: str) -> str:
    """The host, unless it is a platform that many unrelated entities share."""
    host = host_of(url)
    return "" if any(host == h or host.endswith(f".{h}") for h in _SHARED_HOSTS) else host


class ContactInfo(BaseModel):
    email: str = ""
    phone: str = ""
    discord: str = ""
    socials: dict[str, str] = Field(default_factory=dict)

    @field_validator("email", mode="before")
    @classmethod
    def _email(cls, value: Any) -> str:
        found = _EMAIL.search(tidy(value, 300).lower())
        return found.group(0) if found else ""

    @field_validator("phone", mode="before")
    @classmethod
    def _phone(cls, value: Any) -> str:
        text = tidy(value, 40)
        return text if 5 <= len(re.sub(r"\D", "", text)) <= 20 else ""

    @field_validator("discord", mode="before")
    @classmethod
    def _discord(cls, value: Any) -> str:
        return re.sub(r"^(https?://)?(www\.)?", "", tidy(value, 100))

    @field_validator("socials", mode="before")
    @classmethod
    def _socials(cls, value: Any) -> dict[str, str]:
        items = value.items() if isinstance(value, dict) else ()
        return {tidy(k, 30).lower(): tidy(v, 200) for k, v in list(items)[:12] if k and v}


def _attribute(value: Any) -> Any:
    if value is None or isinstance(value, bool | int | float):
        return value
    if isinstance(value, list | tuple):
        return [tidy(v, 200) for v in value[:30] if v not in (None, "")]
    return tidy(value, 2000)


class EntityDraft(BaseModel):
    entity_type: EntityType
    external_id: str = ""
    title: str
    subtitle: str = ""
    url: str = ""
    lat: float | None = Field(None, ge=-90, le=90, allow_inf_nan=False)
    lng: float | None = Field(None, ge=-180, le=180, allow_inf_nan=False)
    city: str = ""
    country: str = ""
    contacts: ContactInfo = Field(default_factory=ContactInfo)
    attributes: dict[str, Any] = Field(default_factory=dict)
    score: int | None = Field(None, ge=0, le=100)  # only if the finder can judge fit itself
    reason: str = ""

    @field_validator("title", mode="before")
    @classmethod
    def _title(cls, value: Any) -> str:
        if not (text := tidy(value, 300)):
            raise ValueError("a title is required")
        return text

    @field_validator("subtitle", "city", "reason", "external_id", mode="before")
    @classmethod
    def _text(cls, value: Any, info: Any) -> str:
        return tidy(value, {"subtitle": 300, "city": 120, "reason": 1000, "external_id": 200}[info.field_name])

    @field_validator("country", mode="before")
    @classmethod
    def _country(cls, value: Any) -> str:
        code = tidy(value, 10).upper()
        return code if re.fullmatch(r"[A-Z]{2}", code) else ""

    _url = field_validator("url", mode="before")(classmethod(lambda cls, v: web_url(v)))

    @field_validator("attributes", mode="before")
    @classmethod
    def _attributes(cls, value: Any) -> dict[str, Any]:
        if not isinstance(value, dict):
            raise ValueError("attributes must be an object")
        kept = {k: _attribute(v) for k, v in value.items() if isinstance(k, str) and KEY.fullmatch(k)}
        kept = {k: v for k, v in list(kept.items())[:MAX_ATTRIBUTES] if v not in (None, "", [])}
        if len(json.dumps(kept).encode()) > MAX_ATTRIBUTE_BYTES:
            raise ValueError(f"attributes are larger than {MAX_ATTRIBUTE_BYTES:,} bytes")
        return kept

    @model_validator(mode="after")
    def _complete(self) -> EntityDraft:
        if (self.lat is None) != (self.lng is None):
            self.lat = self.lng = None
        self.external_id = self.external_id or self.url[:200] or fingerprint(self)
        return self

    def text(self) -> str:
        """Everything readable, lower case, for matching filters and search words."""
        values = [self.title, self.subtitle, self.city, *map(_words_of, self.attributes.values())]
        return " ".join(filter(None, values)).lower()


def _words_of(value: Any) -> str:
    return ", ".join(value) if isinstance(value, list) else value if isinstance(value, str) else ""


def fingerprint(d: Any) -> str:
    """The same shop found by two finders gets the same value. Branches of a chain do not."""
    name = re.sub(r"[\W_]+", "", d.title.lower())
    if d.lat is not None and d.lng is not None:
        identity = f"geo:{name}:{d.lat:.3f}:{d.lng:.3f}"
    elif d.entity_type in ("job", "product", "event") and d.url:
        identity = f"url:{d.url.split('#')[0].rstrip('/').lower()}"
    elif host := own_host(d.url):
        identity = f"host:{host}"
    elif d.contacts.email or d.contacts.phone:
        identity = f"contact:{d.contacts.email or re.sub(r'\D', '', d.contacts.phone)}"
    else:
        identity = f"name:{name}:{d.city.lower()}:{d.country}:{d.url}"
    return hashlib.sha256(f"{d.entity_type}|{identity}".encode()).hexdigest()[:32]
