"""Workspace presets: data files, so adding a niche needs no code."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db.models import PitchTemplate, Query, Workspace

# For places, businesses and anything else that is not a creator.
GENERAL_TEMPLATE = {
    "name": "Places and businesses",
    "kind": "general",
    "subject": "{{creator_name}} and {{product_name}}",
    "body": "Hi,\n\nI'm {{sender_name}} from {{product_name}}. {{product_pitch}}\n\nI think {{creator_name}} could be a "
    "good fit for working together. Who is the right person to talk to about it?\n\nThanks,\n{{sender_name}}\n"
    "{{product_name}}\n{{product_url}}",
}
ORDER = ["gaming", "indie_games", "saas", "ecommerce", "custom"]


class FocusOption(BaseModel):
    id: str
    label: str
    keywords: list[str]


class TemplateSeed(BaseModel):
    name: str
    kind: str
    subject: str
    body: str


class Preset(BaseModel):
    id: str
    name: str
    icon: str
    description: str
    niche_description: str
    focus_options: list[FocusOption] = Field(default_factory=list)
    exclude_keywords: list[str] = Field(default_factory=list)
    min_subscribers: int
    max_subscribers: int
    min_avg_views: int
    kpi_label: str
    events: dict[str, str]
    tracking_hint: str
    templates: list[TemplateSeed]


@lru_cache
def load_presets() -> dict[str, Preset]:
    folder = Path(__file__).parent
    return {pid: Preset(**json.loads((folder / f"{pid}.json").read_text("utf-8"))) for pid in ORDER}


def add_queries(
    s: Session,
    workspace: Workspace,
    texts: list[str],
    source: str,
    campaign_id: int | None = None,
    regions: list[str] | None = None,
    languages: list[str] | None = None,
) -> int:
    """Create one query per text and target region/language, skipping ones that already exist."""
    region = (regions or workspace.target_regions or [""])[0:3] or [""]
    language = ((languages or workspace.target_languages) or [""])[0]
    existing = {
        (q.text, q.region, q.language) for q in s.scalars(select(Query).where(Query.workspace_id == workspace.id))
    }
    added = 0
    for text in dict.fromkeys(t.strip().lower() for t in texts if t.strip()):
        for code in region:
            key = (text[:200], code, language)
            if key in existing:
                continue
            existing.add(key)
            s.add(
                Query(
                    workspace_id=workspace.id,
                    campaign_id=campaign_id,
                    text=key[0],
                    region=code,
                    language=language,
                    source=source,
                )
            )
            added += 1
    return added


def create_workspace(
    s: Session, *, name: str, preset_id: str, focus: list[str] | None = None, **overrides: Any
) -> Workspace:
    preset = load_presets()[preset_id]
    chosen = [f for f in preset.focus_options if not focus or f.id in focus]
    keywords = overrides.pop("keywords", None) or list(dict.fromkeys(kw for option in chosen for kw in option.keywords))
    values: dict[str, Any] = {
        "niche_description": preset.niche_description,
        "exclude_keywords": preset.exclude_keywords,
        "min_subscribers": preset.min_subscribers,
        "max_subscribers": preset.max_subscribers,
        "min_avg_views": preset.min_avg_views,
        "kpi_label": preset.kpi_label,
    }
    values |= {k: v for k, v in overrides.items() if v not in (None, "")}
    workspace = Workspace(name=name, preset=preset_id, keywords=keywords, **values)
    s.add(workspace)
    s.flush()
    for seed in preset.templates:
        s.add(PitchTemplate(workspace_id=workspace.id, **seed.model_dump()))
    s.add(PitchTemplate(workspace_id=workspace.id, **GENERAL_TEMPLATE))
    add_queries(s, workspace, keywords, "preset")
    s.flush()
    return workspace
