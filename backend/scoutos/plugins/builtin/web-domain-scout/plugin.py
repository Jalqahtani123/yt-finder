"""Websites and their public contact details, one polite request at a time."""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Any
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

from scoutos_sdk import Entity, Page, Plugin, PluginError, parse_html

CONTACT = re.compile(r"contact|about|impressum|imprint|team|support|kontakt|contacto|sobre|press", re.I)
PLATFORMS = ("google.", "facebook.com", "instagram.com", "twitter.com", "x.com", "youtube.com", "linkedin.com",
             "wikipedia.org", "apple.com", "tiktok.com", "pinterest.", "amazon.", "github.com", "medium.com", "t.me",
             "whatsapp.com", "wa.me", "discord.", "reddit.com", "cloudflare.com", "w3.org", "schema.org")  # fmt: skip
AGENT = "ScoutOS"
MAX_CONTACT_PAGES = 3


def host_of(url: str) -> str:
    return (urlsplit(url).hostname or "").lower().removeprefix("www.")


def as_url(text: str) -> str:
    text = text.strip().strip("<>\"',")
    return text if re.match(r"https?://", text, re.I) else f"https://{text}"


def organisation(page: Page) -> dict[str, Any]:
    """What the site says about itself in schema.org data."""
    blocks = [b for b in page.data if isinstance(b, dict)]
    blocks += [g for b in blocks for g in b.get("@graph", []) if isinstance(g, dict)]
    for block in blocks:
        kind = block.get("@type", "")
        kind = kind[0] if isinstance(kind, list) and kind else str(kind)
        if block.get("name") and (
            block.get("email") or block.get("telephone") or re.search("Organi|Business|Store|Corp", kind)
        ):
            return {"name": str(block["name"]), "kind": kind, "email": str(block.get("email") or ""),
                    "phone": str(block.get("telephone") or "")}  # fmt: skip
    return {}


class WebDomainScout(Plugin):
    def __init__(self, *args: Any) -> None:
        super().__init__(*args)
        self._robots: dict[str, RobotFileParser | None] = {}

    def test(self) -> str:
        if self.config.get("brave_api_key"):
            self._brave("example", 1)
            return "Brave Search accepted the key"
        return "Ready. Web search is off until you add a Brave key"

    def _allowed(self, url: str) -> bool:
        parts = urlsplit(url)
        root = f"{parts.scheme}://{parts.netloc}"
        if root not in self._robots:
            rules = None
            try:
                answer = self.http.get(f"{root}/robots.txt", timeout=10, cache=86400, retries=0)
                if answer.ok and "html" not in answer.headers.get("content-type", ""):
                    rules = RobotFileParser()
                    rules.parse(answer.text.splitlines())
            except PluginError:
                rules = None
            self._robots[root] = rules
        rules = self._robots[root]
        return rules is None or rules.can_fetch(AGENT, url)

    def _page(self, url: str) -> Page | None:
        if not self._allowed(url):
            return None
        answer = self.http.get(url, timeout=20, retries=0)
        if not answer.ok or "html" not in answer.headers.get("content-type", "html"):
            return None
        return parse_html(answer.text, answer.url)

    def read(self, url: str) -> dict[str, Any] | None:
        """The home page, then the likeliest contact pages until there is an email."""
        host = host_of(url)
        home = self._page(url)
        if home is None:
            return None
        pages, contact_page = [home], ""
        contacts = self._contacts(home)
        links = [u for u in home.links if host_of(u) == host and CONTACT.search(urlsplit(u).path)]
        for link in list(dict.fromkeys(links))[:MAX_CONTACT_PAGES]:
            if contacts["email"]:
                break
            try:
                page = self._page(link)
            except PluginError:
                continue
            if page:
                pages.append(page)
                contacts = self._merge(contacts, self._contacts(page))
                contact_page = contact_page or link
        if not contacts["email"] and self.config.get("use_browser"):
            contacts = self._look(url, contacts)
        about = organisation(home)
        contacts["email"] = contacts["email"] or about.get("email", "")
        contacts["phone"] = contacts["phone"] or about.get("phone", "")
        name = about.get("name") or home.meta.get("og:site_name") or re.split(r"\s+[|\u2013\u2014-]\s+", home.title)[0]
        return {
            "title": name or host,
            "subtitle": host,
            "url": f"{urlsplit(url).scheme}://{urlsplit(url).netloc}",
            "contacts": contacts,
            "attributes": {
                "description": home.description[:500],
                "language": home.language,
                "organisation": about.get("name", ""),
                "kind": about.get("kind", ""),
                "contact_page": contact_page or next(iter(links), ""),
                "pages_read": len(pages),
            },
        }

    def _contacts(self, page: Page) -> dict[str, Any]:
        mail = "\n".join(f"contact email: {m}" for m in page.emails)
        found = self.contacts(mail, page.text[:60_000], "\n".join(page.links))
        return {**found, "phone": next(iter(page.phones), "") or found["phone"]}

    @staticmethod
    def _merge(a: dict[str, Any], b: dict[str, Any]) -> dict[str, Any]:
        merged = {k: a.get(k) or b.get(k) or "" for k in ("email", "phone", "discord")}
        return {**merged, "socials": {**b.get("socials", {}), **a.get("socials", {})}}

    def _look(self, url: str, contacts: dict[str, Any]) -> dict[str, Any]:
        self.progress(f"Opening {host_of(url)} in the live browser")
        try:
            seen = self.browser.read(url)
        except PluginError as exc:
            self.log(f"The live browser could not read {host_of(url)}: {exc}")
            return contacts
        socials = {k: seen[k] for k in ("twitter", "instagram") if seen.get(k)}
        email = next(iter(seen.get("emails", [])), "")
        return self._merge(contacts, {"email": email, "discord": seen.get("discord"), "socials": socials})

    def _brave(self, text: str, limit: int) -> list[str]:
        key = self.config.get("brave_api_key")
        if not key:
            raise PluginError("Add a Brave Search key in this plugin's settings to search the web")
        answer = self.http.get(
            "https://api.search.brave.com/res/v1/web/search",
            params={"q": text, "count": min(20, limit)},
            headers={"X-Subscription-Token": key, "Accept": "application/json"},
        )
        if answer.status in (401, 403, 422):
            raise PluginError("Brave Search refused the key")
        results = answer.raise_for_status().json().get("web", {}).get("results", [])
        return [r["url"] for r in results if r.get("url")]

    def search(self, query: dict[str, Any]) -> Iterable[Entity]:
        limit = query["limit"]
        if query.get("domains"):
            urls = [as_url(d) for d in query["domains"] if d.strip()]
        elif query.get("directory_url"):
            source = query["directory_url"]
            page = self._page(source)
            if page is None:
                raise PluginError("That page could not be read, or it asks crawlers to stay away")
            urls = [u for u in page.links if host_of(u) != host_of(source)]
            urls = [u for u in urls if not any(p in f"{host_of(u)}/" for p in PLATFORMS)]
        elif query.get("query"):
            urls = self._brave(query["query"], limit)
        else:
            raise PluginError("List some websites, or give a page that links to them")
        roots = {host_of(u): f"{urlsplit(u).scheme}://{urlsplit(u).netloc}/" for u in reversed(urls) if host_of(u)}
        order = [h for h in dict.fromkeys(host_of(u) for u in urls) if h][:limit]
        if not order:
            raise PluginError("There were no websites to read")
        missed = 0
        for number, host in enumerate(order, 1):
            self.progress(f"Reading {host} ({number} of {len(order)})")
            try:
                found = self.read(roots[host])
            except PluginError as exc:
                self.log(f"{host}: {exc}")
                found = None
            if not found:
                missed += 1
                continue
            yield Entity("domain", host, **found)
        if missed == len(order):
            raise PluginError(f"None of the {missed} sites could be read")

    def enrich(self, entity: dict[str, Any]) -> dict[str, Any]:
        if not entity.get("url"):
            raise PluginError(f"{entity['title']} has no website to read")
        found = self.read(entity["url"])
        if not found:
            raise PluginError(f"{host_of(entity['url'])} could not be read, or it asks crawlers to stay away")
        details = {k: v for k, v in found["attributes"].items() if k in ("description", "contact_page", "language")}
        return {"contacts": found["contacts"], "attributes": details}
