"""The ScoutOS plugin SDK, version 1. Standard library only; see docs/PLUGIN_SDK.md.

from scoutos_sdk import Entity, Plugin

class Finder(Plugin):
    def search(self, query):
        for item in self.http.get("https://api.example.com/items", params=query).json():
            yield Entity("business", item["id"], item["name"], url=item["website"])
"""

from __future__ import annotations

import inspect
import json
import os
import re
import time
from collections.abc import Iterable
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin, urlsplit

SDK_VERSION = 1
__all__ = ["Entity", "ExportFile", "Page", "Plugin", "PluginError", "Response", "parse_html"]


class PluginError(Exception):
    """A problem to show to the user as written, such as "Check your API key"."""


class Entity(dict):
    """One result. Only the type, a stable ID and a title are required."""

    def __init__(
        self,
        entity_type: str,
        external_id: Any,
        title: str,
        *,
        subtitle: str = "",
        url: str = "",
        lat: float | None = None,
        lng: float | None = None,
        city: str = "",
        country: str = "",
        contacts: dict[str, Any] | None = None,
        attributes: dict[str, Any] | None = None,
        score: int | None = None,
        reason: str = "",
    ) -> None:
        super().__init__(
            entity_type=entity_type, external_id=str(external_id), title=title, subtitle=subtitle, url=url, lat=lat,
            lng=lng, city=city, country=country, contacts=contacts or {}, attributes=attributes or {}, score=score,
            reason=reason,
        )  # fmt: skip


class ExportFile(dict):
    def __init__(self, name: str, content: str, mime: str = "text/plain") -> None:
        super().__init__(name=name, content=content, mime=mime)


class Response:
    def __init__(self, data: dict[str, Any]) -> None:
        self.status: int = data["status"]
        self.url: str = data["url"]
        self.headers: dict[str, str] = data["headers"]
        self.text: str = data["text"]

    @property
    def ok(self) -> bool:
        return self.status < 400

    def json(self) -> Any:
        try:
            return json.loads(self.text)
        except ValueError:
            raise PluginError(f"{urlsplit(self.url).hostname} did not send JSON") from None

    def raise_for_status(self) -> Response:
        if not self.ok:
            raise PluginError(f"{urlsplit(self.url).hostname} returned an error ({self.status})")
        return self


class _Link:
    """Newline-separated JSON to and from ScoutOS."""

    def __init__(self, reader: Any, writer: Any) -> None:
        self._reader, self._writer, self._next = reader, writer, 0

    def send(self, message: dict[str, Any]) -> None:
        self._writer.write(json.dumps(message, ensure_ascii=False, default=str) + "\n")
        self._writer.flush()

    def call(self, name: str, **args: Any) -> Any:
        self._next += 1
        self.send({"t": "call", "id": self._next, "name": name, "args": args})
        line = self._reader.readline()
        if not line:
            raise SystemExit("ScoutOS closed the connection")
        reply = json.loads(line)
        if not reply["ok"]:
            raise PluginError(reply["error"])
        return reply["value"]


class _Http:
    """Requests made by ScoutOS on the plugin's behalf: paced per site, size-limited, public addresses only."""

    def __init__(self, link: _Link) -> None:
        self._link = link

    def request(
        self,
        method: str,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        json_body: Any = None,
        data: str | None = None,
        cache: int = 0,
        timeout: float = 30,
        retries: int = 1,
    ) -> Response:
        """`cache` keeps a GET answer for that many seconds. Busy answers (429, 503) are retried after a pause."""
        for attempt in range(retries + 1):
            response = Response(
                self._link.call("http", method=method, url=url, params=params or {}, headers=headers or {},
                                json=json_body, data=data, cache=cache, timeout=timeout)
            )  # fmt: skip
            if response.status not in (429, 502, 503, 504) or attempt == retries:
                break
            wait = response.headers.get("retry-after", "")
            time.sleep(min(30, int(wait)) if wait.isdigit() else 5 * (attempt + 1))
        return response

    def get(self, url: str, **kw: Any) -> Response:
        return self.request("GET", url, **kw)

    def post(self, url: str, **kw: Any) -> Response:
        return self.request("POST", url, **kw)


class _Browser:
    def __init__(self, link: _Link) -> None:
        self._link = link

    def read(self, url: str) -> dict[str, Any]:
        """Visit a site in the live browser, where people can watch. Returns the contacts and links it found."""
        return self._link.call("browse", url=url)


class _Files:
    """Files the user placed in the server's `plugin-files` folder. Needs `filesystem_readonly`."""

    def __init__(self, root: str) -> None:
        self._root = root

    def _path(self, name: str) -> str:
        if not self._root:
            raise PluginError("This plugin does not have the filesystem_readonly permission")
        path = os.path.realpath(os.path.join(self._root, name))
        if not path.startswith(os.path.realpath(self._root) + os.sep):
            raise PluginError("That file is outside the plugin-files folder")
        return path

    def names(self) -> list[str]:
        root = os.path.dirname(self._path("x"))
        return sorted(n for n in os.listdir(root) if os.path.isfile(os.path.join(root, n)))

    def read(self, name: str) -> str:
        with open(self._path(name), encoding="utf-8", errors="replace") as handle:
            return handle.read()


class Plugin:
    """Subclass this once in your entry file and implement the methods for your capabilities."""

    def __init__(self, link: _Link, config: dict[str, Any], meta: dict[str, Any], files: str = "") -> None:
        self.config, self.meta = config, meta
        self.http, self.browser, self.files = _Http(link), _Browser(link), _Files(files)
        self._link = link

    # Capabilities -------------------------------------------------------------------

    def test(self) -> str:
        """Check the settings. Return a short success message, or raise PluginError."""
        return "Ready"

    def search(self, query: dict[str, Any]) -> Iterable[Entity]:
        raise NotImplementedError

    def enrich(self, entity: dict[str, Any]) -> dict[str, Any]:
        """Return the fields to add: url, contacts, attributes and so on."""
        raise NotImplementedError

    def score(self, entities: list[dict[str, Any]], goal: str) -> list[dict[str, Any]]:
        """One {"score": 0-100, "reason": "..."} per entity, in order."""
        raise NotImplementedError

    def action(self, action_id: str, entity: dict[str, Any]) -> str:
        """Do something with one entity. Return a message for the user."""
        raise NotImplementedError

    def export(self, entities: list[dict[str, Any]]) -> ExportFile:
        raise NotImplementedError

    # Helpers ------------------------------------------------------------------------

    @property
    def dry_run(self) -> bool:
        """True while ScoutOS must not change anything outside this server."""
        return bool(self.meta.get("dry_run"))

    def progress(self, text: str) -> None:
        """Shown live while the plugin runs."""
        self._link.send({"t": "progress", "text": str(text)[:300]})

    def log(self, text: str) -> None:
        """Written to the server log."""
        self._link.send({"t": "log", "text": str(text)[:2000]})

    def contacts(self, *texts: str) -> dict[str, Any]:
        """Find an email, phone, Discord and social profiles in any text or HTML."""
        return self._link.call("contacts", text="\n".join(texts)[:400_000])


class Page(HTMLParser):
    """The useful parts of an HTML page: title, description, language, text, links, emails and phone numbers."""

    _SKIP = {"script", "style", "noscript", "template", "svg"}

    def __init__(self, base_url: str) -> None:
        super().__init__(convert_charrefs=True)
        self.base_url = base_url
        self.title = self.description = self.language = ""
        self.links: list[str] = []
        self.emails: list[str] = []
        self.phones: list[str] = []
        self.meta: dict[str, str] = {}
        self.data: list[Any] = []  # JSON-LD blocks
        self._text: list[str] = []
        self._skip = 0
        self._in_title = False
        self._json: list[str] | None = None

    @property
    def text(self) -> str:
        return re.sub(r"\s+", " ", " ".join(self._text)).strip()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k: v or "" for k, v in attrs}
        if tag == "script" and a.get("type", "").lower() == "application/ld+json":
            self._json = []
        if tag in self._SKIP:
            self._skip += 1
        elif tag == "html":
            self.language = a.get("lang", "")[:2].lower()
        elif tag == "title":
            self._in_title = True
        elif tag == "meta":
            name = (a.get("name") or a.get("property", "")).lower()
            if name:
                self.meta.setdefault(name, a.get("content", "").strip())
        elif tag == "a" and a.get("href"):
            href = a["href"].strip()
            if href.lower().startswith("mailto:"):
                self.emails.append(href[7:].split("?")[0])
            elif href.lower().startswith("tel:"):
                self.phones.append(href[4:])
            else:
                try:
                    self.links.append(urljoin(self.base_url, href).split("#")[0])
                except ValueError:
                    return

    def handle_endtag(self, tag: str) -> None:
        if tag == "script" and self._json is not None:
            try:
                block = json.loads("".join(self._json))
                self.data += block if isinstance(block, list) else [block]
            except ValueError:
                pass
            self._json = None
        if tag in self._SKIP:
            self._skip = max(0, self._skip - 1)
        elif tag == "title":
            self._in_title = False

    def handle_data(self, data: str) -> None:
        if self._json is not None:
            self._json.append(data)
        elif self._in_title:
            self.title += data
        elif not self._skip:
            self._text.append(data)

    def close(self) -> None:
        super().close()
        self.title = re.sub(r"\s+", " ", self.title).strip()
        self.description = self.meta.get("description") or self.meta.get("og:description", "")
        self.links = list(dict.fromkeys(link for link in self.links if link.startswith("http")))


def parse_html(text: str, base_url: str) -> Page:
    page = Page(base_url)
    page.feed(text[:2_000_000])
    page.close()
    return page


def _dispatch(module: Any, link: _Link, request: dict[str, Any], files: str) -> Any:
    kinds = [c for _, c in inspect.getmembers(module, inspect.isclass) if issubclass(c, Plugin) and c is not Plugin]
    own = [c for c in kinds if c.__module__ == module.__name__] or kinds
    if len(own) != 1:
        raise PluginError(f"The entry file must define one Plugin class; it defines {len(own)}")
    plugin = own[0](link, request.get("config", {}), request.get("meta", {}), files)
    op, data = request["op"], request.get("input", {})
    if op == "search":
        count = 0
        for entity in plugin.search(data) or ():
            link.send({"t": "entity", "entity": dict(entity)})
            count += 1
        return {"count": count}
    if op == "test":
        return str(plugin.test() or "Ready")
    if op == "enrich":
        return dict(plugin.enrich(data) or {})
    if op == "score":
        return list(plugin.score(data["entities"], data.get("goal", "")))
    if op == "action":
        return str(plugin.action(data["action"], data["entity"]) or "Done")
    if op == "export":
        return dict(plugin.export(data["entities"]))
    raise PluginError(f"Unknown operation {op}")
