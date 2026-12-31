"""`scoutos-plugin.json`: what a plugin is, what it may do, and the forms and fields built from it."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Literal

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from ..entities.schemas import EntityType

FILENAME = "scoutos-plugin.json"
SDK_VERSION = 1
Category = Literal["source", "enricher", "scorer", "action", "map_layer", "exporter"]
Permission = Literal["network", "browser", "secrets", "filesystem_readonly"]
Capability = Literal["search", "enrich", "score", "stream_browser", "export", "geo_plot", "action"]
_HOST = re.compile(r"\*|(\*\.)?([a-z0-9-]+\.)+[a-z]{2,}")
_FIELD_TYPES = {"string", "number", "integer", "boolean", "array"}


class ManifestError(ValueError):
    """The plugin cannot be used. The message is safe to show."""


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EntityFieldSpec(Strict):
    key: str = Field(pattern=r"^[a-z][a-z0-9_]{0,39}$")
    label: str = Field(min_length=1, max_length=60)
    type: Literal["text", "number", "url", "rating", "boolean", "tags", "date"] = "text"
    badge: bool = False  # shown next to the title
    filter: bool = False  # offered as a filter in the queue


class ActionSpec(Strict):
    id: str = Field(pattern=r"^[a-z][a-z0-9_]{0,39}$")
    label: str = Field(min_length=1, max_length=60)
    confirm: str = Field("", max_length=300)  # asked before it runs


class LabelSpec(Strict):
    one: str = Field(max_length=40)
    many: str = Field(max_length=40)


class EntitySchema(Strict):
    entity_type: EntityType
    label: LabelSpec | None = None
    fields: list[EntityFieldSpec] = Field(default_factory=list, max_length=40)
    actions: list[ActionSpec] = Field(default_factory=list, max_length=10)


def check_form(schema: dict[str, Any], what: str) -> dict[str, Any]:
    """A flat JSON Schema object that ScoutOS can turn into a form."""
    if not schema:
        return {"type": "object", "properties": {}}
    if '"$ref"' in json.dumps(schema):
        raise ValueError(f"{what} cannot use $ref")
    try:
        Draft202012Validator.check_schema(schema)
    except SchemaError as exc:
        raise ValueError(f"{what} is not valid JSON Schema: {exc.message}") from exc
    if schema.get("type") != "object" or not isinstance(schema.get("properties"), dict):
        raise ValueError(f'{what} must have "type": "object" and "properties"')
    for key, field in schema["properties"].items():
        if not isinstance(field, dict) or field.get("type") not in _FIELD_TYPES:
            raise ValueError(f"{what}: {key} needs a type of {', '.join(sorted(_FIELD_TYPES))}")
        if field["type"] == "array" and (field.get("items") or {}).get("type") != "string":
            raise ValueError(f"{what}: {key} can only be a list of strings")
    return schema


def is_secret(field: dict[str, Any]) -> bool:
    return bool(field.get("secret") or field.get("format") == "password")


class Manifest(Strict):
    id: str = Field(pattern=r"^[a-z][a-z0-9]*(-[a-z0-9]+)*$", min_length=3, max_length=50)
    name: str = Field(min_length=1, max_length=80)
    version: str = Field(pattern=r"^\d+\.\d+\.\d+([-+][\w.]+)?$")
    author: str = Field("", max_length=120)
    license: str = Field("", max_length=60)
    description: str = Field(min_length=1, max_length=400)
    homepage: str = Field("", pattern=r"^(https://\S+)?$", max_length=300)
    category: Category
    permissions: list[Permission] = Field(default_factory=list)
    network_hosts: list[str] = Field(default_factory=lambda: ["*"], max_length=30)
    capabilities: list[Capability] = Field(min_length=1)
    config_schema: dict[str, Any] = Field(default_factory=lambda: check_form({}, ""))
    input_schema: dict[str, Any] = Field(default_factory=lambda: check_form({}, ""))
    entity_schema: EntitySchema | None = None
    guide: list[str] = Field(default_factory=list, max_length=12)  # steps shown beside the settings
    notice: str = Field("", max_length=600)  # terms of a service it uses, shown before it runs
    notice_url: str = Field("", pattern=r"^(https://\S+)?$", max_length=300)
    entry: str = Field("plugin.py", pattern=r"^[A-Za-z_][\w]*\.py$")
    timeout_seconds: int = Field(180, ge=5, le=900)
    sdk: int = Field(1, ge=1)

    @field_validator("network_hosts")
    @classmethod
    def _hosts(cls, values: list[str]) -> list[str]:
        for host in values:
            if not _HOST.fullmatch(host):
                raise ValueError(f"{host} is not a host name like api.example.com or *.example.com")
        return values

    @field_validator("config_schema", "input_schema")
    @classmethod
    def _forms(cls, value: dict[str, Any], info: Any) -> dict[str, Any]:
        return check_form(value, info.field_name)

    @model_validator(mode="after")
    def _consistent(self) -> Manifest:
        if self.sdk > SDK_VERSION:
            raise ValueError(f"it needs plugin SDK {self.sdk}; this ScoutOS has {SDK_VERSION}. Update ScoutOS first")
        if any(map(is_secret, self.config_schema["properties"].values())) and "secrets" not in self.permissions:
            raise ValueError('config_schema has a secret field, so permissions must include "secrets"')
        if "stream_browser" in self.capabilities and "browser" not in self.permissions:
            raise ValueError('the stream_browser capability needs the "browser" permission')
        if "geo_plot" in self.capabilities:
            keys = set(self.input_schema["properties"])
            if "search" not in self.capabilities or not {"lat", "lng", "radius_m"} <= keys:
                raise ValueError("geo_plot needs the search capability and lat, lng and radius_m in input_schema")
        if self.entity_schema and self.entity_schema.actions and "action" not in self.capabilities:
            raise ValueError('entity_schema has actions, so capabilities must include "action"')
        if "search" in self.capabilities and not self.entity_schema:
            raise ValueError("a plugin that can search needs an entity_schema")
        return self

    @property
    def secret_keys(self) -> list[str]:
        return [k for k, f in self.config_schema["properties"].items() if is_secret(f)]


def parse(text: str) -> Manifest:
    try:
        return Manifest.model_validate(json.loads(text))
    except json.JSONDecodeError as exc:
        raise ManifestError(f"{FILENAME} is not valid JSON (line {exc.lineno}): {exc.msg}") from exc
    except ValidationError as exc:
        first = exc.errors()[0]
        where = ".".join(str(p) for p in first["loc"])
        raise ManifestError(
            f"{FILENAME}: {where + ': ' if where else ''}{first['msg'].removeprefix('Value error, ')}"
        ) from exc


def load(folder: Path) -> Manifest:
    path = folder / FILENAME
    if not path.is_file():
        raise ManifestError(f"There is no {FILENAME} in that plugin")
    if path.stat().st_size > 200_000:
        raise ManifestError(f"{FILENAME} is too large")
    manifest = parse(path.read_text("utf-8"))
    if not (folder / manifest.entry).is_file():
        raise ManifestError(f"The entry file {manifest.entry} is missing")
    return manifest


def check_values(schema: dict[str, Any], values: dict[str, Any]) -> dict[str, Any]:
    """Drop unknown and empty fields, fill defaults and validate. Raises ManifestError with one readable sentence."""
    fields = schema["properties"]
    clean = {k: v for k, v in values.items() if k in fields and v not in (None, "", [])}
    clean = {k: f["default"] for k, f in fields.items() if "default" in f} | clean
    problem = next(iter(Draft202012Validator(schema).iter_errors(clean)), None)
    if problem:
        key = problem.path[0] if problem.path else ""
        if problem.validator == "required":
            missing = [k for k in schema.get("required", []) if k not in clean]
            raise ManifestError(f"Fill in {', '.join(fields.get(k, {}).get('title', k) for k in missing)}")
        label = fields.get(key, {}).get("title", key) if key else "Settings"
        raise ManifestError(f"{label}: {problem.message[:200]}")
    return clean
