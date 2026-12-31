"""The creator network: who features, collaborates with, or is the same person as whom."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db.models import Creator, CreatorLink

SHOWN = ("pending", "approved")


def network(s: Session, workspace_id: int) -> dict[str, Any]:
    links = s.execute(
        select(CreatorLink.source_id, CreatorLink.target_id, CreatorLink.kind).where(
            CreatorLink.workspace_id == workspace_id, CreatorLink.target_id.is_not(None)
        )
    ).all()
    ids = {i for a, b, _ in links for i in (a, b)}
    rows = {
        c.id: c
        for c in s.scalars(
            select(Creator).where(Creator.workspace_id == workspace_id, Creator.id.in_(ids), Creator.status.in_(SHOWN))
        )
    }
    parent = {i: i for i in rows}

    def root(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    edges = []
    for a, b, kind in links:
        if a in rows and b in rows and a != b:
            parent[root(a)] = root(b)
            edges.append({"source": a, "target": b, "kind": kind})
    groups: dict[int, list[Creator]] = defaultdict(list)
    linked = {i for e in edges for i in (e["source"], e["target"])}
    for i in linked:
        groups[root(i)].append(rows[i])
    clusters = []
    for members in groups.values():
        members.sort(key=lambda c: (c.status != "approved", -c.avg_views))
        clusters.append(
            {
                "name": members[0].title,
                "reach": round(sum(c.avg_views for c in members)),
                "approved": sum(c.status == "approved" for c in members),
                "members": [
                    {
                        "id": c.id,
                        "title": c.title,
                        "status": c.status,
                        "stage": c.stage,
                        "platform": c.platform,
                        "avg_views": c.avg_views,
                        "ai_score": c.ai_score,
                    }
                    for c in members
                ],
            }
        )
    clusters.sort(key=lambda c: (-c["approved"], -len(c["members"]), -c["reach"]))
    return {"clusters": clusters, "edges": edges}
