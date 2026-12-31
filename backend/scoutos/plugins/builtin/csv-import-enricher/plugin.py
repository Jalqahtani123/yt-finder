"""Rows of a spreadsheet as results, with missing contacts filled in from each website."""

from __future__ import annotations

import csv
import hashlib
import io
import re
import time
from collections.abc import Iterable
from typing import Any

from scoutos_sdk import Entity, ExportFile, Plugin, PluginError, parse_html

MAX_ROWS = 1000
READING_SECONDS = 700  # after this the remaining rows are imported without reading their websites
COLUMNS = {
    "title": (
        "name",
        "title",
        "company",
        "business",
        "business name",
        "company name",
        "organisation",
        "organization",
        "place",
    ),
    "url": ("website", "url", "site", "web", "domain", "homepage", "link"),
    "email": ("email", "e-mail", "mail", "email address", "contact email"),
    "phone": ("phone", "telephone", "tel", "phone number", "mobile"),
    "discord": ("discord",),
    "instagram": ("instagram", "ig"),
    "twitter": ("twitter", "x"),
    "facebook": ("facebook", "fb"),
    "city": ("city", "town", "locality"),
    "country": ("country", "country code", "country_code"),
    "lat": ("lat", "latitude", "y"),
    "lng": ("lng", "lon", "long", "longitude", "x_coord"),
    "subtitle": ("subtitle", "tagline", "summary", "type"),
    "id": ("id", "external_id", "ref"),
}
EXPORT = ("title", "subtitle", "entity_type", "url", "email", "phone", "discord", "city", "country", "lat", "lng",
          "ai_score", "status")  # fmt: skip


def number(text: str) -> float | None:
    try:
        return float(text.replace(",", ".")) if text else None
    except ValueError:
        return None


def key_of(name: str) -> str:
    key = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:40]
    return key if re.match(r"[a-z]", key) else f"field_{key}"[:40]


def safe(value: Any) -> Any:
    """A cell that starts like a formula must not run when the file is opened in a spreadsheet."""
    return f"'{value}" if isinstance(value, str) and value[:1] in "=+-@\t\r" else value


def read_rows(text: str) -> tuple[list[dict[str, str]], dict[str, str]]:
    text = text.lstrip("\ufeff")
    try:
        dialect: Any = csv.Sniffer().sniff(text[:5000], ",;\t|")
    except csv.Error:
        dialect = csv.excel
    reader = csv.DictReader(io.StringIO(text), dialect=dialect)
    names = [n for n in reader.fieldnames or [] if n]
    lookup = {n.strip().lower(): n for n in names}
    columns = {field: lookup[a] for field, options in COLUMNS.items() for a in reversed(options) if a in lookup}
    rows = [{k: (v or "").strip() for k, v in row.items() if k and isinstance(v, str | None)} for row in reader]
    return [r for r in rows if any(r.values())], columns


class CsvImport(Plugin):
    def test(self) -> str:
        return "Ready. Choose a file to import"

    def search(self, query: dict[str, Any]) -> Iterable[Entity]:
        rows, columns = read_rows(query["csv"])
        if not rows:
            raise PluginError("The file has no rows below its header")
        if "title" not in columns and "url" not in columns:
            raise PluginError("The first row must name a column \u201cname\u201d or \u201cwebsite\u201d")
        if len(rows) > MAX_ROWS:
            self.progress(f"Taking the first {MAX_ROWS:,} of {len(rows):,} rows")
        began = time.monotonic()
        for index, row in enumerate(rows[:MAX_ROWS], 1):
            get = lambda field, r=row: r.get(columns.get(field, ""), "")  # noqa: E731
            url, title = get("url"), get("title")
            if not title and not url:
                continue
            contacts = {k: get(k) for k in ("email", "phone", "discord")}
            contacts["socials"] = {k: v for k in ("instagram", "twitter", "facebook") if (v := get(k))}
            used = set(columns.values())
            attributes = {key_of(k): v for k, v in row.items() if k not in used and v}
            reading = query.get("fetch_contacts") and time.monotonic() - began < READING_SECONDS
            if url and not contacts["email"] and reading:
                self.progress(f"Reading {url} (row {index} of {min(len(rows), MAX_ROWS)})")
                contacts = self._fill(url, contacts)
            name = title or re.sub(r"^(https?://)?(www\.)?", "", url).split("/")[0]
            stable = get("id") or url or hashlib.sha256("|".join(row.values()).encode()).hexdigest()[:20]
            yield Entity(
                query["entity_type"], stable, name, subtitle=get("subtitle"), url=url, lat=number(get("lat")),
                lng=number(get("lng")), city=get("city"), country=get("country"), contacts=contacts,
                attributes=attributes,
            )  # fmt: skip

    def _fill(self, url: str, contacts: dict[str, Any]) -> dict[str, Any]:
        address = url if re.match(r"https?://", url, re.I) else f"https://{url}"
        try:
            answer = self.http.get(address, timeout=15, retries=0, cache=86400)
        except PluginError as exc:
            self.log(f"{url}: {exc}")
            return contacts
        if not answer.ok:
            return contacts
        page = parse_html(answer.text, answer.url)
        mail = "\n".join(f"contact email: {m}" for m in page.emails)
        found = self.contacts(mail, page.text[:60_000], "\n".join(page.links))
        found["phone"] = next(iter(page.phones), "") or found["phone"]
        merged = {k: contacts.get(k) or found.get(k) or "" for k in ("email", "phone", "discord")}
        return {**merged, "socials": {**found["socials"], **contacts["socials"]}}

    def enrich(self, entity: dict[str, Any]) -> dict[str, Any]:
        if not entity.get("url"):
            raise PluginError(f"{entity['title']} has no website to read")
        return {"contacts": self._fill(entity["url"], entity["contacts"])}

    def export(self, entities: list[dict[str, Any]]) -> ExportFile:
        extra = sorted({k for e in entities for k in e["attributes"]})
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow([*EXPORT, "instagram", *extra])
        for e in entities:
            flat = {**e, **e["contacts"]}
            social = e["contacts"].get("socials", {}).get("instagram", "")
            more = [e["attributes"].get(k, "") for k in extra]
            more = [", ".join(v) if isinstance(v, list) else v for v in more]
            writer.writerow([safe(v) for v in (*(flat.get(k, "") for k in EXPORT), social, *more)])
        return ExportFile("scoutos-export.csv", "\ufeff" + out.getvalue(), "text/csv")
