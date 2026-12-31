"""Where the browser may go. Everything else is refused before a request leaves the machine."""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from urllib.parse import parse_qs, urlsplit

PLATFORMS = {"youtube.com", "youtu.be", "twitch.tv", "kick.com", "tiktok.com"}
LINK_IN_BIO = {
    "linktr.ee", "beacons.ai", "bio.link", "carrd.co", "lnk.bio", "allmylinks.com", "solo.to", "stan.store",
    "campsite.bio", "msha.ke", "hoo.be", "snipfeed.co", "linkin.bio", "taplink.cc", "komi.io", "bento.me",
}  # fmt: skip
CONSENT = {"consent.google.com"}  # YouTube's cookie notice lives here in some regions
DEMO = {"creators.example", "links.example"}

# Second line of defence for redirects, which the request filter cannot see.
RESOLVER_RULES = ",".join(
    f"MAP {pattern} ~NOTFOUND"
    for pattern in ("localhost", "*.localhost", "*.local", "*.internal", "127.*", "10.*", "192.168.*", "169.254.*",
                    "0.0.0.0", "[::1]", "[fc*", "[fd*", "[fe80*", *(f"172.{n}.*" for n in range(16, 32)))
)  # fmt: skip


class Policy:
    def __init__(self, extra: str = "", demo: bool = False, site: str = "") -> None:
        custom = {d.strip().lower().lstrip(".") for d in extra.replace(" ", ",").split(",") if d.strip()}
        self.site = {site} if site else set()
        self.domains = PLATFORMS | LINK_IN_BIO | CONSENT | custom | self.site | (DEMO if demo else set())
        self._resolved: dict[str, bool] = {}

    def allows(self, url: str) -> bool:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower().rstrip(".")
        if parts.scheme not in ("http", "https") or parts.username or parts.password:
            return False
        return any(host == d or host.endswith(f".{d}") for d in self.domains)

    def is_link_in_bio(self, url: str) -> bool:
        host = (urlsplit(url).hostname or "").lower().removeprefix("www.")
        known = self.domains - PLATFORMS - CONSENT - self.site - {"creators.example"}
        return self.allows(url) and any(host == d or host.endswith(f".{d}") for d in known)

    async def is_private(self, url: str) -> bool:
        """True when a page asset points at this machine or its network."""
        host = (urlsplit(url).hostname or "").lower()
        if host not in self._resolved:
            self._resolved[host] = await _is_private_host(host)
        return self._resolved[host]


def _private_ip(value: str) -> bool:
    return not ipaddress.ip_address(value.split("%")[0]).is_global


async def _is_private_host(host: str) -> bool:
    if not host or host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
        return True
    try:
        return _private_ip(host)
    except ValueError:
        pass
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except OSError:
        return False  # the browser will fail to resolve it too, or a proxy resolves it
    return any(_private_ip(info[4][0]) for info in infos)


def unwrap(url: str) -> str:
    """YouTube wraps outbound links in /redirect?q=<real address>."""
    parts = urlsplit(url)
    if (parts.hostname or "").endswith("youtube.com") and parts.path == "/redirect":
        return parse_qs(parts.query).get("q", [url])[0]
    return url


def profile_url(platform: str, url: str) -> str:
    """The page most likely to hold contact details."""
    base = url.rstrip("/")
    return f"{base}/about" if platform in ("twitch", "kick") and not base.endswith("/about") else base
