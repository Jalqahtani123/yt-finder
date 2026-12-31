"""Places from OpenStreetMap: Nominatim finds the area, Overpass finds what is in it."""

from __future__ import annotations

import math
import re
from collections.abc import Iterable
from typing import Any

from scoutos_sdk import Entity, Plugin, PluginError

WEEK = 7 * 86400
SHOPS = {
    "bakery", "supermarket", "convenience", "books", "games", "toys", "video_games", "clothes", "shoes", "jewelry",
    "beauty", "hairdresser", "furniture", "electronics", "computer", "mobile_phone", "bicycle", "car", "car_repair",
    "florist", "gift",
}  # fmt: skip
OFFICES = {"estate_agent", "lawyer", "accountant", "it"}
SPECIAL = {
    "any_shop": ('["shop"]',),
    "any_office": ('["office"]',),
    "comic": ('["shop"="books"]["books"~"comic"]', '["shop"~"^(comics?|anime)$"]'),
    "games": ('["shop"="games"]', '["shop"="toys"]["name"~"game",i]', '["amenity"="cafe"]["board_games"="yes"]'),
    "marketing": ('["office"~"^(advertising_agency|marketing)$"]',),
    "pet": ('["shop"="pet"]',),
    "gym": ('["leisure"="fitness_centre"]',),
    "art_gallery": ('["tourism"="gallery"]', '["shop"="art"]'),
    "events_venue": ('["amenity"="events_venue"]',),
    "coworking_space": ('["amenity"="coworking_space"]', '["office"="coworking"]'),
    **{k: (f'["tourism"="{k}"]',) for k in ("museum", "attraction", "viewpoint", "hotel", "hostel", "guest_house")},
    **{k: (f'["leisure"="{k}"]',) for k in ("sports_centre", "park")},
}
SOCIAL = ("instagram", "facebook", "twitter", "tiktok", "youtube")


def filters(category: str) -> tuple[str, ...]:
    if category in SPECIAL:
        return SPECIAL[category]
    key = "shop" if category in SHOPS else "office" if category in OFFICES else "amenity"
    return (f'["{key}"="{category}"]',)


def build_query(category: str, name: str, lat: float, lng: float, radius: int, limit: int) -> str:
    # The name goes into a quoted regular expression, so both kinds of special character are escaped.
    text = re.sub(r"[\"\\\n\r]", " ", name).strip()
    text = re.sub(r"([.^$*+?()\[\]{}|])", r"\\\\\1", text)
    named = f'["name"~"{text}",i]' if text else '["name"]'
    # A box is many times cheaper for the server than a circle. `search` drops what falls in its corners.
    up = radius / 111_320
    side = up / max(0.01, math.cos(math.radians(lat)))
    box = f"{max(-90, lat - up):.6f},{max(-180, lng - side):.6f},{min(90, lat + up):.6f},{min(180, lng + side):.6f}"
    parts = "".join(f"nwr{f}{named};" for f in filters(category))
    return f"[out:json][timeout:25][bbox:{box}];({parts});out center tags {math.ceil(limit * 1.4)};"


def metres(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    a, b = math.radians(lat1), math.radians(lat2)
    half = math.sin((b - a) / 2) ** 2 + math.cos(a) * math.cos(b) * math.sin(math.radians(lng2 - lng1) / 2) ** 2
    return 12_742_000 * math.asin(math.sqrt(min(1, half)))


def place(element: dict[str, Any], wanted: str) -> Entity | None:
    tags = element.get("tags", {})
    centre = element.get("center", element)
    if not tags.get("name") or "lat" not in centre:
        return None
    get = lambda *keys: next((tags[k] for k in keys if tags.get(k)), "")  # noqa: E731
    kind = next((tags[k] for k in ("shop", "amenity", "tourism", "leisure", "office") if tags.get(k)), wanted)
    street = " ".join(filter(None, (get("addr:street", "addr:place"), get("addr:housenumber"))))
    ref = f"{element['type']}/{element['id']}"
    return Entity(
        "place",
        ref,
        tags["name"],
        subtitle=kind.replace("_", " ").capitalize(),
        url=get("website", "contact:website", "url"),
        lat=centre["lat"],
        lng=centre["lon"],
        city=get("addr:city", "addr:town", "addr:village", "addr:suburb"),
        country=get("addr:country"),
        contacts={
            "email": get("email", "contact:email"),
            "phone": get("phone", "contact:phone", "contact:mobile").split(";")[0],
            "socials": {k: v for k in SOCIAL if (v := get(f"contact:{k}", k))},
        },
        attributes={
            "category": kind,
            "address": ", ".join(filter(None, (street, get("addr:postcode")))),
            "opening_hours": get("opening_hours"),
            "brand": get("brand", "operator"),
            "cuisine": [c.strip().replace("_", " ") for c in get("cuisine").split(";") if c.strip()],
            "wheelchair": get("wheelchair"),
            "osm_url": f"https://www.openstreetmap.org/{ref}",
        },
    )


class MapPlacesScout(Plugin):
    def _locate(self, text: str) -> dict[str, Any]:
        base = self.config["nominatim_url"].rstrip("/")
        params = {"q": text, "format": "jsonv2", "limit": 1, "addressdetails": 1}
        found = self.http.get(f"{base}/search", params=params, cache=WEEK).raise_for_status().json()
        if not found:
            raise PluginError(f"\u201c{text}\u201d is not on the map. Try a nearby town")
        return found[0]

    def _around(self, lat: float, lng: float) -> dict[str, Any]:
        """The town and country of a point, for places that do not say. One lookup per search."""
        base = self.config["nominatim_url"].rstrip("/")
        params = {"lat": round(lat, 3), "lon": round(lng, 3), "format": "jsonv2", "zoom": 12}
        answer = self.http.get(f"{base}/reverse", params=params, cache=WEEK)
        return answer.json() if answer.ok else {}

    def _overpass(self, text: str) -> list[dict[str, Any]]:
        """Ask the first server, then the second. Public ones are often busy, and that is no reason to insist."""
        problem = "The map server is busy. Try again in a few minutes, or use a smaller radius"
        for url in dict.fromkeys(filter(None, (self.config["overpass_url"], self.config.get("overpass_backup_url")))):
            try:
                answer = self.http.get(url, params={"data": text}, cache=3600, timeout=32, retries=0)
            except PluginError as exc:
                self.log(str(exc))
                continue
            if answer.ok:
                data = answer.json()
                if "error" not in str(data.get("remark", "")).lower():
                    return data.get("elements", [])
                problem = "That search was too big for the map server. Try a smaller radius"
            elif answer.status == 400:
                raise PluginError("The map server did not understand the search")
            self.log(f"{url} answered {answer.status}")
        raise PluginError(problem)

    def test(self) -> str:
        self._locate("Greenwich")
        url = self.config["overpass_url"].rsplit("/", 1)[0] + "/status"
        self.http.get(url).raise_for_status()
        return "Both map services answered"

    def search(self, query: dict[str, Any]) -> Iterable[Entity]:
        lat, lng = query.get("lat"), query.get("lng")
        if lat is None or lng is None:
            if not query.get("location"):
                raise PluginError("Say where to look: a town, or a point on the map")
            self.progress(f"Finding {query['location']}")
            area = self._locate(query["location"])
            lat, lng = float(area["lat"]), float(area["lon"])
        else:
            try:
                area = self._around(lat, lng)
            except PluginError:
                area = {}
        near = area.get("address", {})
        town = next((near[k] for k in ("city", "town", "village", "municipality") if near.get(k)), "")
        country = near.get("country_code", "").upper()

        category = query["category"]
        self.progress(f"Looking for {category.replace('_', ' ')} within {query['radius_m']:,} m")
        text = build_query(category, query.get("name", ""), lat, lng, query["radius_m"], query["limit"])
        sent = 0
        for element in self._overpass(text):
            entity = place(element, category)
            if entity and sent < query["limit"] and metres(lat, lng, entity["lat"], entity["lng"]) <= query["radius_m"]:
                sent += 1
                entity["city"] = entity["city"] or town
                entity["country"] = entity["country"] or country
                yield entity
