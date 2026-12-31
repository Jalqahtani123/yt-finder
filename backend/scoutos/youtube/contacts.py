"""Pull business contacts and collaborator mentions out of public descriptions."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_EMAIL = re.compile(r"(?<![\w.+-])([A-Za-z0-9][\w.+-]{0,63}@(?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,24})(?![\w-])")
_OBFUSCATED = re.compile(
    r"([A-Za-z0-9][\w.+-]{0,63})\s*(?:\[at\]|\(at\)|\{at\}|\s+at\s+)\s*([A-Za-z0-9-]+)"
    r"\s*(?:\[dot\]|\(dot\)|\{dot\}|\s+dot\s+|\.)\s*(com|net|org|gg|io|co|tv|me|dev)\b",
    re.I,
)
_DISCORD_INVITE = re.compile(r"(?:https?://)?(?:www\.)?discord(?:\.gg|(?:app)?\.com/invite)/([A-Za-z0-9-]{2,40})", re.I)
_DISCORD_TAG = re.compile(
    r"discord(?:\s*(?:tag|user(?:name)?|dm))?\s*[:\-–]\s*@?([a-z0-9_.]{2,32}(?:#\d{4})?)(?![\w/])", re.I
)
_TWITTER = re.compile(r"(?:https?://)?(?:www\.|mobile\.)?(?<![\w.])(?:twitter|x)\.com/@?([A-Za-z0-9_]{1,15})\b", re.I)
_TWITTER_LABEL = re.compile(r"(?:twitter|\bx)\s*[:\-–]\s*@([A-Za-z0-9_]{2,15})\b", re.I)
_INSTAGRAM = re.compile(r"(?:https?://)?(?:www\.)?instagram\.com/([A-Za-z0-9_.]{1,30})", re.I)
_INSTAGRAM_LABEL = re.compile(r"(?:instagram|\big)\s*[:\-–]\s*@([A-Za-z0-9_.]{2,30})", re.I)
_URL = re.compile(r"https?://[^\s<>\"')\]]+", re.I)
_MENTION = re.compile(r"(?<![\w@/.])@([A-Za-z0-9_][\w.\-]{2,29})")

_NOT_PROFILES = {"home", "share", "intent", "i", "search", "hashtag", "p", "reel", "reels", "explore", "stories"}
_JUNK_DOMAINS = {"example.com", "email.com", "domain.com", "sentry.io", "youtube.com"}
_JUNK_SUFFIX = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg")
_BUSINESS_HINT = re.compile(r"business|sponsor|collab|contact|inquir|enquir|booking|promo|partner|e-?mail", re.I)
_FREE_MAIL = {"gmail.com", "outlook.com", "hotmail.com", "yahoo.com", "icloud.com", "proton.me", "protonmail.com"}


@dataclass
class Contacts:
    emails: list[str] = field(default_factory=list)
    discord: str = ""
    twitter: str = ""
    instagram: str = ""
    links: list[str] = field(default_factory=list)

    @property
    def email(self) -> str:
        return self.emails[0] if self.emails else ""


def extract_emails(text: str) -> list[str]:
    """Emails ranked so the likeliest business address comes first."""
    scored: dict[str, int] = {}

    def add(address: str, start: int) -> None:
        address = address.strip(".-").lower()
        local, _, domain = address.partition("@")
        if domain in _JUNK_DOMAINS or address.endswith(_JUNK_SUFFIX) or local in {"noreply", "no-reply"}:
            return
        score = 0
        if _BUSINESS_HINT.search(text[max(0, start - 60) : start]):
            score += 3
        if _BUSINESS_HINT.search(local) or local.startswith(("biz", "team", "hello", "mgmt")):
            score += 2
        if domain not in _FREE_MAIL:
            score += 1
        scored[address] = max(score, scored.get(address, -1))

    for match in _EMAIL.finditer(text):
        add(match.group(1), match.start())
    for match in _OBFUSCATED.finditer(text):
        add(f"{match.group(1)}@{match.group(2)}.{match.group(3)}", match.start())
    return sorted(scored, key=lambda a: -scored[a])


def _profile(patterns: tuple[re.Pattern[str], ...], text: str) -> str:
    for pattern in patterns:
        for match in pattern.finditer(text):
            name = match.group(1).strip(".")
            if name and name.lower() not in _NOT_PROFILES:
                return name
    return ""


def parse_contacts(*texts: str) -> Contacts:
    text = "\n".join(t for t in texts if t)
    invite = _DISCORD_INVITE.search(text)
    tag = _DISCORD_TAG.search(text)
    if invite:
        discord = f"discord.gg/{invite.group(1)}"
    elif tag and tag.group(1).lower() not in {"https", "http", "discord.gg", "discord.com"}:
        discord = tag.group(1)
    else:
        discord = ""
    return Contacts(
        emails=extract_emails(text),
        discord=discord,
        twitter=_profile((_TWITTER, _TWITTER_LABEL), text),
        instagram=_profile((_INSTAGRAM, _INSTAGRAM_LABEL), text),
        links=list(dict.fromkeys(u.rstrip(".,;:!") for u in _URL.findall(text)))[:40],
    )


def collab_mentions(*texts: str, exclude: str = "") -> list[str]:
    own = exclude.lstrip("@").lower()
    found: dict[str, None] = {}
    for text in texts:
        cleaned = _EMAIL.sub(" ", _URL.sub(" ", text or ""))
        for name in _MENTION.findall(cleaned):
            name = name.rstrip(".-")
            if name.lower() not in {own, "gmail", "everyone", "here"}:
                found.setdefault(f"@{name}", None)
    return list(found)
