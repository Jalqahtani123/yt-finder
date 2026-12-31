"""What a plugin may ask ScoutOS to do for it. Every permission is checked here, outside the plugin's process."""

from __future__ import annotations

import contextlib
import ipaddress
import json
import logging
import re
import socket
import threading
import time
import urllib.request
from collections import OrderedDict
from collections.abc import Callable
from typing import Any
from urllib.parse import urljoin, urlsplit

import httpx

from .. import __version__
from ..youtube.contacts import parse_contacts
from .manifest import Manifest

log = logging.getLogger(__name__)
MAX_BYTES = 6_000_000
MAX_REDIRECTS = 5
PACE_SECONDS = 1.0  # the least time between two requests to one site, across all plugins and workspaces
CACHE_ENTRIES = 400
READ_ONLY = ("GET", "HEAD")
_PHONE = re.compile(r"(?<![\w.])(\+\d[\d\s().-]{7,18}\d)(?![\w-])")


class Refused(RuntimeError):
    """The plugin asked for something it may not have. The message is safe to show."""


def _is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%")[0])
    mapped = getattr(ip, "ipv4_mapped", None)
    return (mapped or ip).is_global and not ip.is_multicast


def resolve(host: str) -> list[str]:
    """Every address of a host. Raises Refused if any of them is on this machine or its network."""
    if host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
        raise Refused(f"{host} is on a private network")
    try:
        found = [str(info[4][0]) for info in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)]
    except (OSError, UnicodeError) as exc:
        raise httpx.ConnectError(f"{host} could not be found") from exc
    if not all(map(_is_public, found)):
        raise Refused(f"{host} is on a private network")
    return found


class PinnedTransport(httpx.HTTPTransport):
    """Connects to the exact address that was checked, so a DNS answer cannot change in between."""

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        host = request.url.host
        if not request.extensions.get("private_ok"):
            address = resolve(host)[0]
            request.extensions = {**request.extensions, "sni_hostname": host}
            request.url = request.url.copy_with(host=address)
        return super().handle_request(request)


def build_client(contact: str = "") -> httpx.Client:
    """Services such as OpenStreetMap ask every client to say what it is, and ideally whom to write to."""
    agent = f"ScoutOS/{__version__} (self-hosted{f'; contact: {contact}' if contact else ''})"
    common = {"headers": {"User-Agent": agent}, "follow_redirects": False}
    if urllib.request.getproxies().keys() & {"http", "https", "all"}:
        return httpx.Client(**common)  # the proxy resolves names; `_check` still refuses private ones it can see
    return httpx.Client(transport=PinnedTransport(), **common)


class Web:
    """Shared by all plugin runs: one connection pool, one pace per site and one cache."""

    def __init__(self, client: httpx.Client | None = None, pace: float = PACE_SECONDS) -> None:
        self.client = client or build_client()
        self.pace, self.pinned = pace, isinstance(self.client._transport, PinnedTransport)
        self._next: dict[str, float] = {}
        self._cache: OrderedDict[str, tuple[float, dict[str, Any]]] = OrderedDict()
        self._lock = threading.Lock()

    def wait_turn(self, host: str, should_stop: Callable[[], bool]) -> None:
        with self._lock:
            now = time.monotonic()
            turn = max(now, self._next.get(host, 0))
            self._next[host] = turn + self.pace
        while (left := turn - time.monotonic()) > 0:
            if should_stop():
                raise Refused("Stopped")
            time.sleep(min(left, 0.25))

    def cached(self, key: str) -> dict[str, Any] | None:
        with self._lock:
            hit = self._cache.get(key)
            if hit and hit[0] > time.time():
                self._cache.move_to_end(key)
                return hit[1]
        return None

    def remember(self, key: str, value: dict[str, Any], seconds: int) -> None:
        with self._lock:
            self._cache[key] = (time.time() + min(seconds, 7 * 86400), value)
            while len(self._cache) > CACHE_ENTRIES:
                self._cache.popitem(last=False)

    def fetch(
        self,
        method: str,
        url: str,
        allowed: Callable[[str], None],
        should_stop: Callable[[], bool] = lambda: False,
        private_ok: Callable[[str], bool] = lambda host: False,
        timeout: float = 30,
        **kw: Any,
    ) -> tuple[httpx.Response, bytes, str]:
        """Follow redirects by hand, so every hop is checked like the first."""
        for _ in range(MAX_REDIRECTS + 1):
            parts = urlsplit(url)
            host = (parts.hostname or "").lower()
            if parts.scheme not in ("http", "https") or not host or parts.username or parts.password:
                raise Refused("Only plain http and https addresses can be opened")
            allowed(host)
            private = private_ok(host)
            if not private and not self.pinned:
                with contextlib.suppress(httpx.ConnectError):  # only the proxy may know it, and it reports failures
                    resolve(host)
            self.wait_turn(host, should_stop)
            with self.client.stream(
                method,
                url,
                timeout=httpx.Timeout(min(timeout, 90), connect=10),
                extensions={"private_ok": private},
                **kw,
            ) as response:
                body = bytearray()
                for chunk in response.iter_bytes():
                    body += chunk
                    if len(body) > MAX_BYTES:
                        raise Refused(f"{host} sent more than {MAX_BYTES // 1_000_000} MB")
            target = response.headers.get("location")
            if response.is_redirect and target and method in READ_ONLY:
                url, kw["params"] = urljoin(url, target), None
                continue
            return response, bytes(body), url
        raise Refused(f"{urlsplit(url).hostname} redirected too many times")

    def close(self) -> None:
        self.client.close()


class Broker:
    """Answers one running plugin's requests."""

    def __init__(
        self,
        web: Web,
        manifest: Manifest,
        config: dict[str, Any],
        simulate: bool,
        should_stop: Callable[[], bool] = lambda: False,
        browse: Callable[[str], dict[str, Any]] | None = None,
    ) -> None:
        self.web, self.manifest, self.config, self.simulate = web, manifest, config, simulate
        self.should_stop, self._browse = should_stop, browse
        self.deadline = float("inf")  # set by the runner, so a slow site cannot outlast the plugin's time
        # A server address an admin typed into the settings is allowed, even on the local network.
        fields = manifest.config_schema["properties"]
        self.own_hosts = {
            (urlsplit(str(config.get(k, ""))).hostname or "").lower()
            for k, f in fields.items()
            if f.get("format") == "uri"
        } - {""}

    def _need(self, permission: str) -> None:
        if permission not in self.manifest.permissions:
            raise Refused(f"{self.manifest.name} does not have the {permission} permission")

    def _allowed(self, host: str) -> None:
        for pattern in self.manifest.network_hosts:
            if pattern in ("*", host) or (pattern.startswith("*.") and host.endswith(pattern[1:])):
                return
        if host not in self.own_hosts:
            raise Refused(f"{self.manifest.name} did not declare that it connects to {host}")

    def answer(self, name: str, args: dict[str, Any]) -> Any:
        handler = {"http": self._http, "browse": self._open, "contacts": self._contacts}.get(name)
        if not handler:
            raise Refused(f"Unknown request {name}")
        return handler(**args)

    def _http(
        self,
        method: str,
        url: str,
        params: dict[str, Any],
        headers: dict[str, str],
        json: Any = None,
        data: str | None = None,
        cache: int = 0,
        timeout: float = 30,
    ) -> dict[str, Any]:
        self._need("network")
        method = method.upper()
        if self.simulate and method not in READ_ONLY:
            raise Refused("Dry run: nothing was sent")
        key = f"{url}?{sorted(params.items())}|{sorted(headers.items())}" if cache and method == "GET" else ""
        if key and (hit := self.web.cached(key)):
            return hit
        blocked = {"host", "content-length", "transfer-encoding", "connection"}
        extra = {str(k): str(v) for k, v in headers.items() if k.lower() not in blocked}
        kw: dict[str, Any] = {"params": params or None, "headers": extra}
        if json is not None:
            kw["json"] = json
        elif data is not None:
            kw["content"] = data
        try:
            response, body, final = self.web.fetch(
                method,
                url,
                self._allowed,
                self.should_stop,
                self.own_hosts.__contains__,
                max(1, min(timeout, self.deadline - time.monotonic())),
                **kw,
            )
        except httpx.TimeoutException as exc:
            raise Refused(f"{urlsplit(url).hostname} took too long to answer") from exc
        except (httpx.HTTPError, httpx.InvalidURL) as exc:
            raise Refused(f"{urlsplit(url).hostname} could not be reached ({type(exc).__name__})") from exc
        keep = ("content-type", "retry-after", "link", "x-ratelimit-remaining", "last-modified", "etag")
        value = {
            "status": response.status_code,
            "url": final,
            "headers": {k: v for k, v in response.headers.items() if k.lower() in keep},
            "text": body.decode(response.charset_encoding or "utf-8", "replace"),
        }
        if key and response.status_code == 200:
            self.web.remember(key, value, cache)
        return value

    def _open(self, url: str) -> dict[str, Any]:
        self._need("browser")
        if not self._browse:
            raise Refused("The live browser is not available")
        return self._browse(url)

    def _contacts(self, text: str) -> dict[str, Any]:
        found = parse_contacts(text)
        phone = _PHONE.search(text)
        socials = {k: v for k, v in (("twitter", found.twitter), ("instagram", found.instagram)) if v}
        for name, pattern in (("facebook", r"facebook\.com/([\w.-]{3,60})"), ("linkedin", r"linkedin\.com/((?:company|in)/[\w%-]{2,80})"),
                              ("tiktok", r"tiktok\.com/@([\w.]{2,40})"), ("youtube", r"youtube\.com/(@[\w.-]{3,40})")):  # fmt: skip
            hit = re.search(pattern, text, re.I)
            if hit and hit.group(1).lower() not in ("sharer", "sharer.php", "share", "tr", "plugins", "dialog"):
                socials[name] = hit.group(1)
        return {
            "email": found.email,
            "emails": found.emails[:10],
            "phone": phone.group(1).strip() if phone else "",
            "discord": found.discord,
            "socials": socials,
        }


def redact(text: str, secrets: list[str]) -> str:
    """A plugin's own messages must never carry a key into the interface or the log."""
    for value in secrets:
        for form in {value, json.dumps(value)[1:-1]}:
            if len(form) >= 4:
                text = text.replace(form, "••••")
    return text
