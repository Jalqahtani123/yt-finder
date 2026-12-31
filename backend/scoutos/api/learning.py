from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from ..core.clock import iso
from ..core.deps import Reviewer, Viewer
from ..core.events import emit
from ..db.models import AIFeedbackRule, Entity, EntityFeedback, Query
from ..entities import metrics as entity_metrics
from ..entities import rules as entity_rules
from ..entities.schemas import EntityType
from ..learning import fewshot, metrics, rules
from ..learning.bandit import precision

router = APIRouter(prefix="/api/learning", tags=["learning lab"])


class RuleIn(BaseModel):
    entity_type: EntityType = "creator"
    kind: Literal["filter", "guidance"]
    description: str = Field("", max_length=500)
    field: str = "text"
    operator: str = "contains"
    pattern: str = Field("", max_length=300)


class RulePatch(BaseModel):
    description: str | None = Field(None, min_length=1, max_length=500)
    pattern: str | None = Field(None, max_length=300)
    status: Literal["active", "suggested", "disabled"] | None = None


class QueryIn(BaseModel):
    text: str = Field(min_length=2, max_length=200)
    region: str = Field("", max_length=2)
    language: str = Field("", max_length=2)


class QueryPatch(BaseModel):
    status: Literal["active", "paused"]


class LearningSettings(BaseModel):
    auto_apply_filters: bool


def rule_out(r: AIFeedbackRule) -> dict[str, Any]:
    fields = ("id", "kind", "field", "operator", "pattern", "description", "reason_code", "status", "source",
              "evidence_count", "hits", "meta", "entity_type")  # fmt: skip
    return {f: getattr(r, f) for f in fields} | {"created_at": iso(r.created_at)}


def query_out(q: Query) -> dict[str, Any]:
    fields = ("id", "text", "region", "language", "source", "status", "runs", "found", "approved", "rejected")
    score = precision(q)
    return {f: getattr(q, f) for f in fields} | {
        "precision": round(score * 100, 1) if score is not None else None,
        "last_run_at": iso(q.last_run_at),
    }


def _entity_examples(c: Viewer, entity_type: str) -> dict[str, list[dict[str, Any]]]:
    rows = c.db.execute(
        select(EntityFeedback, Entity)
        .join(Entity, Entity.id == EntityFeedback.entity_id)
        .where(
            EntityFeedback.workspace_id == c.ws,
            Entity.entity_type == entity_type,
            EntityFeedback.undone.is_(False),
            EntityFeedback.score != 0,
        )
        .order_by(EntityFeedback.id.desc())
        .limit(60)
    ).all()

    def out(f: EntityFeedback, e: Entity) -> dict[str, Any]:
        place = ", ".join(filter(None, (e.subtitle, e.city, e.country)))
        why = f.note or f.reason_code.replace("_", " ").lower()
        return {
            "creator_id": None, "ref": f"entity:{e.id}", "title": e.title, "note": f.note, "reason": f.reason_code,
            "line": f"{e.title}: {place}{'. ' + why if why else ''}", "created_at": iso(f.created_at),
        }  # fmt: skip

    good = [out(f, e) for f, e in rows if f.score > 0][:5]
    return {"approved": good, "rejected": [out(f, e) for f, e in rows if f.score < 0][:10]}


@router.get("")
def overview(c: Viewer, entity_type: EntityType = "creator") -> dict[str, Any]:
    creators = entity_type == "creator"
    rows = c.db.scalars(
        select(AIFeedbackRule)
        .where(
            AIFeedbackRule.workspace_id == c.ws,
            AIFeedbackRule.entity_type == entity_type,
            AIFeedbackRule.kind != "penalty",
        )
        .order_by(AIFeedbackRule.hits.desc(), AIFeedbackRule.id.desc())
    ).all()
    penalties = c.db.scalars(
        select(AIFeedbackRule)
        .where(
            AIFeedbackRule.workspace_id == c.ws,
            AIFeedbackRule.entity_type == entity_type,
            AIFeedbackRule.kind == "penalty",
        )
        .order_by(AIFeedbackRule.id.desc())
        .limit(50)
    )
    queries = c.db.scalars(select(Query).where(Query.workspace_id == c.ws)).all() if creators else []
    ranked = sorted(queries, key=lambda q: (-(precision(q) if precision(q) is not None else -1), -q.approved, q.text))
    if creators:
        examples = {k: [e.as_dict() for e in v] for k, v in fewshot.build_examples(c.db, c.ws).items()}
        kpis, trends = metrics.kpis(c.db, c.ws), metrics.trends(c.db, c.ws)
    else:
        examples = _entity_examples(c, entity_type)
        kpis = entity_metrics.kpis(c.db, c.ws, entity_type)
        trends = entity_metrics.trends(c.db, c.ws, entity_type)
    total_penalties = c.db.scalar(
        select(func.count(AIFeedbackRule.id)).where(
            AIFeedbackRule.workspace_id == c.ws,
            AIFeedbackRule.entity_type == entity_type,
            AIFeedbackRule.kind == "penalty",
        )
    )
    return {
        "filters": [rule_out(r) for r in rows if r.kind == "filter"],
        "guidance": [rule_out(r) for r in rows if r.kind in ("guidance", "trait")],
        "penalties": [rule_out(r) for r in penalties],
        "queries": [query_out(q) for q in ranked],
        "examples": examples,
        "summary": {"precision": kpis["precision"], "punishments": total_penalties, "avoided": kpis["avoided"]},
        "trends": trends,
        "auto_apply_filters": bool(c.workspace.settings.get("auto_apply_filters", False)),
    }


def _validate(entity_type: str, field: str, operator: str, pattern: str) -> None:
    (rules if entity_type == "creator" else entity_rules).validate(field, operator, pattern)


def _describe(entity_type: str, field: str, operator: str, pattern: str) -> str:
    if entity_type == "creator":
        return rules.describe(field, operator, pattern)
    return entity_rules.describe(entity_type, field, operator, pattern)


@router.post("/rules", status_code=201)
def add_rule(body: RuleIn, c: Reviewer) -> dict[str, Any]:
    description = body.description.strip()
    if body.kind == "filter":
        try:
            _validate(body.entity_type, body.field, body.operator, body.pattern)
        except rules.RuleError as exc:
            raise HTTPException(422, str(exc)) from exc
        description = description or _describe(body.entity_type, body.field, body.operator, body.pattern.strip())
    elif not description:
        raise HTTPException(422, "Write the instruction you want the AI to follow")
    rule = AIFeedbackRule(
        workspace_id=c.ws,
        entity_type=body.entity_type,
        kind=body.kind,
        field=body.field,
        operator=body.operator,
        pattern=body.pattern.strip(),
        description=description,
        source="manual",
        evidence_count=0,
    )
    c.db.add(rule)
    c.db.flush()
    c.audit("rule.create", "rule", rule.id, description=description)
    emit(c.db, c.ws, "rules", {})
    c.db.commit()
    return rule_out(rule)


@router.patch("/rules/{rule_id}")
def edit_rule(rule_id: int, body: RulePatch, c: Reviewer) -> dict[str, Any]:
    rule = c.get(AIFeedbackRule, rule_id)
    if rule.kind == "penalty":
        raise HTTPException(422, "Penalties follow the review. Undo it in the queue instead.")
    if body.pattern is not None and rule.kind == "filter":
        try:
            _validate(rule.entity_type, rule.field, rule.operator, body.pattern)
        except rules.RuleError as exc:
            raise HTTPException(422, str(exc)) from exc
        rule.pattern = body.pattern.strip()
        if body.description is None:
            rule.description = _describe(rule.entity_type, rule.field, rule.operator, rule.pattern)
    if body.description is not None:
        rule.description = body.description.strip()
    if body.status:
        rule.status = body.status
    c.audit("rule.update", "rule", rule.id, **body.model_dump(exclude_none=True))
    emit(c.db, c.ws, "rules", {})
    c.db.commit()
    return rule_out(rule)


@router.delete("/rules/{rule_id}", status_code=204)
def delete_rule(rule_id: int, c: Reviewer) -> None:
    rule = c.get(AIFeedbackRule, rule_id)
    if rule.kind == "penalty":
        raise HTTPException(422, "Penalties follow the review. Undo it in the queue instead.")
    c.db.delete(rule)
    c.audit("rule.delete", "rule", rule_id, description=rule.description)
    emit(c.db, c.ws, "rules", {})
    c.db.commit()


@router.post("/queries", status_code=201)
def add_query(body: QueryIn, c: Reviewer) -> dict[str, Any]:
    query = Query(
        workspace_id=c.ws,
        text=body.text.strip().lower(),
        region=body.region.upper(),
        language=body.language.lower(),
        source="manual",
    )
    c.db.add(query)
    try:
        c.db.flush()
    except IntegrityError as exc:
        raise HTTPException(409, "That search already exists") from exc
    c.audit("query.create", "query", query.id, text=query.text)
    c.db.commit()
    return query_out(query)


@router.patch("/queries/{query_id}")
def edit_query(query_id: int, body: QueryPatch, c: Reviewer) -> dict[str, Any]:
    query = c.get(Query, query_id)
    query.status = body.status
    c.audit("query.update", "query", query.id, status=body.status)
    c.db.commit()
    return query_out(query)


@router.delete("/queries/{query_id}", status_code=204)
def delete_query(query_id: int, c: Reviewer) -> None:
    query = c.get(Query, query_id)
    c.audit("query.delete", "query", query.id, text=query.text)
    c.db.delete(query)
    c.db.commit()


@router.put("/settings")
def save_settings(body: LearningSettings, c: Reviewer) -> dict[str, Any]:
    c.workspace.settings = {**c.workspace.settings, "auto_apply_filters": body.auto_apply_filters}
    c.audit("learning.settings", auto_apply_filters=body.auto_apply_filters)
    c.db.commit()
    return body.model_dump()
