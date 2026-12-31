"""The entity types this workspace knows, with the fields each one shows. Plugins add to these."""

from __future__ import annotations

from typing import Any

from .schemas import TYPES

# Used when results exist but the plugin that declared their fields was removed.
DEFAULT_FIELDS: dict[str, list[dict[str, Any]]] = {
    "place": [
        {"key": "category", "label": "Category", "type": "text", "badge": True, "filter": True},
        {"key": "address", "label": "Address", "type": "text"},
        {"key": "opening_hours", "label": "Opening hours", "type": "text"},
    ],
    "business": [
        {"key": "category", "label": "Category", "type": "text", "badge": True, "filter": True},
        {"key": "address", "label": "Address", "type": "text"},
    ],
    "domain": [
        {"key": "description", "label": "Description", "type": "text"},
        {"key": "language", "label": "Language", "type": "text", "badge": True, "filter": True},
    ],
    "event": [{"key": "starts_at", "label": "Starts", "type": "date", "badge": True}],
    "job": [{"key": "company", "label": "Company", "type": "text", "badge": True, "filter": True}],
    "product": [{"key": "price", "label": "Price", "type": "text", "badge": True}],
}


def describe(counts: dict[str, dict[str, int]], schemas: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Creators first, then every type that has results or a finder, in a stable order.

    `schemas` are the `entity_schema` blocks of enabled plugins. Two plugins can describe one type: fields merge.
    """
    result = []
    for name in TYPES:
        own = [x for x in schemas if x["entity_type"] == name]
        if name != "creator" and name not in counts and not own:
            continue
        fields: dict[str, dict[str, Any]] = {}
        for item in [f for x in own for f in x["fields"]] or DEFAULT_FIELDS.get(name, []):
            fields.setdefault(item["key"], item)
        labels = next((x["label"] for x in own if name == "custom" and x.get("label")), None)
        result.append({"type": name, "label": labels, "counts": counts.get(name, {}), "fields": list(fields.values())})
    return result
